import pytest
from sqlalchemy import select

from app.core.exceptions import ServiceError
from app.database.session import get_session_factory
from app.models import Dataset, User
from app.services import datasets as dataset_service
from app.services import schemas as schema_service

DEFINITION = {"fields": [{"name": "a", "type": "string"}]}


@pytest.fixture
def world():
    session = get_session_factory()()
    owner = User(email="owner@example.com", password_hash="x", role="OPERATOR", is_active=True)
    session.add(owner)
    session.commit()
    yield session, owner
    session.close()


def make(session, owner, name="sales"):
    return dataset_service.create(session, owner, name, "", "CSV")


def test_update_to_an_existing_name_is_refused(world):
    session, owner = world
    make(session, owner, "first")
    second = make(session, owner, "second")
    with pytest.raises(ServiceError) as caught:
        dataset_service.update(session, second, "first", None)
    assert caught.value.code == "DATASET_NAME_TAKEN"


def test_update_leaves_untouched_fields_alone(world):
    session, owner = world
    dataset = make(session, owner)
    updated = dataset_service.update(session, dataset, None, "new description")
    assert updated.name == "sales"
    assert updated.description == "new description"


def test_granting_twice_changes_the_level_instead_of_duplicating(world):
    session, owner = world
    dataset = make(session, owner)
    other = User(email="other@example.com", password_hash="x", role="VIEWER", is_active=True)
    session.add(other)
    session.commit()

    dataset_service.grant(session, dataset, other.id, "VIEW")
    dataset_service.grant(session, dataset, other.id, "MANAGE")
    from app.models import DatasetPermission

    rows = session.scalars(
        select(DatasetPermission).where(DatasetPermission.user_id == other.id)
    ).all()
    assert len(rows) == 1
    assert rows[0].level == "MANAGE"


def test_granting_to_an_unknown_user_is_refused(world):
    from uuid import uuid4

    session, owner = world
    dataset = make(session, owner)
    with pytest.raises(ServiceError) as caught:
        dataset_service.grant(session, dataset, uuid4(), "VIEW")
    assert caught.value.code == "USER_NOT_FOUND"


def test_revoking_a_permission_that_does_not_exist_is_a_404(world):
    from uuid import uuid4

    session, owner = world
    dataset = make(session, owner)
    with pytest.raises(ServiceError) as caught:
        dataset_service.revoke(session, dataset, uuid4())
    assert caught.value.code == "PERMISSION_NOT_FOUND"


def test_listing_filters_by_status(world):
    session, owner = world
    kept = make(session, owner, "kept")
    gone = make(session, owner, "gone")
    dataset_service.archive(session, gone)

    active, total = dataset_service.list_for(session, owner, status="ACTIVE")
    assert total == 1
    assert active[0].id == kept.id


def test_the_page_size_is_capped_at_one_hundred(world):
    session, owner = world
    session.add_all(
        [
            Dataset(
                name=f"d{index}",
                description="",
                source_type="CSV",
                owner_id=owner.id,
                current_schema_version=0,
            )
            for index in range(105)
        ]
    )
    session.commit()
    rows, total = dataset_service.list_for(session, owner, limit=10_000)
    assert total == 105
    assert len(rows) == 100


def test_a_schema_definition_that_is_not_a_field_list_is_refused(world):
    session, owner = world
    dataset = make(session, owner)
    with pytest.raises(ServiceError) as caught:
        schema_service.create_version(session, dataset, owner, {"fields": "not-a-list"})
    assert caught.value.code == "INVALID_SCHEMA"


def test_a_field_without_a_name_is_refused(world):
    session, owner = world
    dataset = make(session, owner)
    with pytest.raises(ServiceError) as caught:
        schema_service.create_version(session, dataset, owner, {"fields": [{"type": "string"}]})
    assert caught.value.field == "fields.0.name"


def test_dataset_defaults_are_set_on_creation(world):
    session, owner = world
    dataset = make(session, owner)
    assert dataset.status == "ACTIVE"
    assert dataset.current_schema_version == 0
    assert isinstance(session.get(Dataset, dataset.id), Dataset)


def test_an_archived_dataset_refuses_a_new_schema(world):
    session, owner = world
    dataset = make(session, owner)
    dataset_service.archive(session, dataset)
    with pytest.raises(ServiceError) as caught:
        schema_service.create_version(session, dataset, owner, DEFINITION)
    assert caught.value.code == "DATASET_ARCHIVED"
    assert caught.value.status == 409


def test_a_concurrent_schema_publish_is_a_conflict_not_a_crash(world):
    from app.models import DatasetSchema

    session, owner = world
    dataset = make(session, owner)
    # Simulates the loser of a race: version 1 already exists, the counter has not caught up.
    session.add(
        DatasetSchema(dataset_id=dataset.id, version=1, definition=DEFINITION, created_by=owner.id)
    )
    session.commit()
    with pytest.raises(ServiceError) as caught:
        schema_service.create_version(session, dataset, owner, DEFINITION)
    assert caught.value.code == "SCHEMA_VERSION_CONFLICT"
    # The status matters: a race is a conflict the caller can retry, not a server fault.
    assert caught.value.status == 409

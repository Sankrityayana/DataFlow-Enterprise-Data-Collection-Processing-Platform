import pytest

from app.core.exceptions import ServiceError
from app.database.session import get_session_factory
from app.models import Dataset, DatasetPermission, User
from app.services.access import dataset_access, permission_for

PASSWORD = "a-long-enough-password"


def make_user(session, email, role="OPERATOR"):
    user = User(email=email, password_hash="x", role=role, is_active=True)
    session.add(user)
    session.commit()
    return user


def make_dataset(session, owner, name="sales"):
    dataset = Dataset(
        name=name, description="", source_type="CSV", owner_id=owner.id, current_schema_version=0
    )
    session.add(dataset)
    session.commit()
    return dataset


@pytest.fixture
def world():
    session = get_session_factory()()
    owner = make_user(session, "owner@example.com")
    stranger = make_user(session, "stranger@example.com")
    admin = make_user(session, "admin@example.com", role="ADMIN")
    viewer = make_user(session, "viewer@example.com", role="VIEWER")
    dataset = make_dataset(session, owner)
    yield session, owner, stranger, admin, viewer, dataset
    session.close()


def test_owner_has_manage(world):
    session, owner, _, _, _, dataset = world
    assert permission_for(session, owner, dataset) == "MANAGE"


def test_admin_has_manage_on_any_dataset(world):
    session, _, _, admin, _, dataset = world
    assert permission_for(session, admin, dataset) == "MANAGE"


def test_a_stranger_has_no_permission(world):
    session, _, stranger, _, _, dataset = world
    assert permission_for(session, stranger, dataset) is None


def test_a_granted_user_gets_that_level(world):
    session, _, stranger, _, _, dataset = world
    session.add(DatasetPermission(dataset_id=dataset.id, user_id=stranger.id, level="VIEW"))
    session.commit()
    assert permission_for(session, stranger, dataset) == "VIEW"


def test_missing_dataset_is_a_404(world):
    from uuid import uuid4

    session, owner, _, _, _, _ = world
    with pytest.raises(ServiceError) as caught:
        dataset_access(session, owner, uuid4())
    assert caught.value.status == 404


def test_forbidden_looks_exactly_like_missing(world):
    from uuid import uuid4

    session, _, stranger, _, _, dataset = world
    forbidden = pytest.raises(ServiceError)
    with forbidden as denied:
        dataset_access(session, stranger, dataset.id)
    with pytest.raises(ServiceError) as missing:
        dataset_access(session, stranger, uuid4())
    assert denied.value.code == missing.value.code
    assert denied.value.message == missing.value.message


def test_view_cannot_escalate_to_manage(world):
    session, _, stranger, _, _, dataset = world
    session.add(DatasetPermission(dataset_id=dataset.id, user_id=stranger.id, level="VIEW"))
    session.commit()
    assert dataset_access(session, stranger, dataset.id, "VIEW") is not None
    with pytest.raises(ServiceError):
        dataset_access(session, stranger, dataset.id, "MANAGE")


def test_viewer_role_with_manage_grant_can_manage(world):
    session, _, _, _, viewer, dataset = world
    session.add(DatasetPermission(dataset_id=dataset.id, user_id=viewer.id, level="MANAGE"))
    session.commit()
    assert dataset_access(session, viewer, dataset.id, "MANAGE") is not None

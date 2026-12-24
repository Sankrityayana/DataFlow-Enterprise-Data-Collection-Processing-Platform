from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import CleaningRule, Dataset, TransformationLog, User
from app.processors import cleaning
from app.services import schemas as schema_service


def _declared(session: Session, dataset: Dataset) -> set[str]:
    schema = schema_service.get_version(session, dataset, dataset.current_schema_version)
    return {field["name"] for field in schema.definition.get("fields", [])}


def _check_fields(
    session: Session, dataset: Dataset, field_name: str, operation: str, configuration: dict
) -> None:
    declared = _declared(session, dataset)
    if field_name not in declared:
        # A rule for a field the schema does not have would never match anything.
        raise ServiceError(
            "INVALID_RULE", f"{field_name} is not a field in the schema", 422, "field_name"
        )
    if operation == "dedupe":
        for key in configuration.get("keys", []):
            if key not in declared:
                raise ServiceError(
                    "INVALID_RULE",
                    f"{key} is not a field in the schema",
                    422,
                    "configuration.keys",
                )


def create(
    session: Session,
    dataset: Dataset,
    author: User,
    rule_name: str,
    field_name: str,
    operation: str,
    configuration: dict,
) -> CleaningRule:
    if dataset.status == "ARCHIVED":
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)
    if dataset.current_schema_version == 0:
        raise ServiceError("SCHEMA_REQUIRED", "define a schema before cleaning rules", 409)

    cleaning.validate_configuration(operation, configuration, "configuration")
    _check_fields(session, dataset, field_name, operation, configuration)

    next_sequence = (
        session.scalar(
            select(func.coalesce(func.max(CleaningRule.sequence), 0)).where(
                CleaningRule.dataset_id == dataset.id
            )
        )
        + 1
    )
    rule = CleaningRule(
        dataset_id=dataset.id,
        sequence=next_sequence,
        rule_name=rule_name,
        field_name=field_name,
        operation=operation,
        configuration=configuration,
        is_active=True,
        created_by=author.id,
    )
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return rule


def list_for(session: Session, dataset: Dataset) -> list[CleaningRule]:
    # Creation order is the order rules run in, so it is also the order they are listed.
    return list(
        session.scalars(
            select(CleaningRule)
            .where(CleaningRule.dataset_id == dataset.id)
            .order_by(CleaningRule.sequence, CleaningRule.id)
        ).all()
    )


def update(
    session: Session,
    rule: CleaningRule,
    rule_name: str | None,
    configuration: dict | None,
    is_active: bool | None,
) -> CleaningRule:
    if configuration is not None:
        cleaning.validate_configuration(rule.operation, configuration, "configuration")
        dataset = session.get(Dataset, rule.dataset_id)
        _check_fields(session, dataset, rule.field_name, rule.operation, configuration)
        rule.configuration = configuration
    if rule_name is not None:
        rule.rule_name = rule_name
    if is_active is not None:
        rule.is_active = is_active
    session.commit()
    session.refresh(rule)
    return rule


def delete(session: Session, rule: CleaningRule) -> None:
    # Cleared here rather than left to ON DELETE SET NULL: SQLite does not enforce it, so
    # the same delete would leave a dangling id in tests and a null in production.
    session.execute(
        sql_update(TransformationLog)
        .where(TransformationLog.rule_id == rule.id)
        .values(rule_id=None)
    )
    session.delete(rule)
    session.commit()

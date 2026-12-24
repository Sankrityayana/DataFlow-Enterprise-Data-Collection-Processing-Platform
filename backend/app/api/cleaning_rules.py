from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user, require_roles
from app.core.envelope import success
from app.core.exceptions import ServiceError
from app.database.session import get_session
from app.models import CleaningRule, Dataset, User
from app.schemas.cleaning import RuleCreate, RuleResponse, RuleUpdate
from app.services import cleaning_rules as rule_service
from app.services.access import dataset_access

router = APIRouter(tags=["cleaning"], dependencies=[Depends(csrf_protect)])


def _present(rule: CleaningRule) -> dict:
    return RuleResponse(
        id=rule.id,
        dataset_id=rule.dataset_id,
        rule_name=rule.rule_name,
        field_name=rule.field_name,
        operation=rule.operation,
        configuration=rule.configuration,
        is_active=rule.is_active,
        sequence=rule.sequence,
    ).model_dump(mode="json")


def _rule(session: Session, user: User, rule_id: UUID) -> CleaningRule:
    rule = session.get(CleaningRule, rule_id)
    if rule is None:
        raise ServiceError("RULE_NOT_FOUND", "no cleaning rule with that id", 404)
    dataset = session.get(Dataset, rule.dataset_id)
    dataset_access(session, user, dataset.id, "MANAGE")
    return rule


@router.get("/datasets/{dataset_id}/cleaning-rules")
def list_rules(
    dataset_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    rules = rule_service.list_for(session, dataset)
    return success({"items": [_present(rule) for rule in rules], "total": len(rules)})


@router.post("/datasets/{dataset_id}/cleaning-rules", status_code=201)
def create_rule(
    dataset_id: UUID,
    payload: RuleCreate,
    user: User = Depends(require_roles("ADMIN")),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    rule = rule_service.create(
        session,
        dataset,
        user,
        payload.rule_name,
        payload.field_name,
        payload.operation,
        payload.configuration,
    )
    return success(_present(rule), "rule created")


@router.patch("/cleaning-rules/{rule_id}")
def update_rule(
    rule_id: UUID,
    payload: RuleUpdate,
    user: User = Depends(require_roles("ADMIN")),
    session: Session = Depends(get_session),
) -> dict:
    rule = _rule(session, user, rule_id)
    updated = rule_service.update(
        session, rule, payload.rule_name, payload.configuration, payload.is_active
    )
    return success(_present(updated), "rule updated")


@router.delete("/cleaning-rules/{rule_id}")
def delete_rule(
    rule_id: UUID,
    user: User = Depends(require_roles("ADMIN")),
    session: Session = Depends(get_session),
) -> dict:
    rule = _rule(session, user, rule_id)
    rule_service.delete(session, rule)
    return success(None, "rule deleted")

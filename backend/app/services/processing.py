from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import (
    Dataset,
    IngestionJob,
    ProcessedRecord,
    QuarantineRecord,
    TransformationLog,
)
from app.processors import cross_rules, validators
from app.processors.cleaning import apply_operation, duplicate_key
from app.processors.validators import SEVERITY_ERROR
from app.services import schemas as schema_service
from app.services.chunks import chunked_records

PROCESSABLE_STATUSES = ("COMPLETED", "COMPLETED_WITH_ERRORS")
DEFAULT_POLICY = "QUARANTINE_NEW"
# Matches the column width: Postgres raises on overflow, SQLite silently stores it.
MAX_REASON_CHARS = 300


def _active_rules(session: Session, dataset: Dataset):
    from app.models import CleaningRule

    return list(
        session.scalars(
            select(CleaningRule)
            .where(CleaningRule.dataset_id == dataset.id, CleaningRule.is_active.is_(True))
            .order_by(CleaningRule.sequence, CleaningRule.id)
        ).all()
    )


def _clean(
    session: Session, job: IngestionJob, dataset: Dataset, batch_size: int | None = None
) -> dict:
    schema = schema_service.get_version(session, dataset, job.schema_version)
    fields = schema.definition.get("fields", [])
    rules = schema.definition.get("rules", [])
    field_types = {field["name"]: field["type"] for field in fields}

    active = _active_rules(session, dataset)
    value_rules = [rule for rule in active if rule.operation != "dedupe"]
    dedupe_rule = next((rule for rule in active if rule.operation == "dedupe"), None)

    # Replacing, not appending: a rule changed after the first run must not double the log.
    session.execute(delete(TransformationLog).where(TransformationLog.job_id == job.id))
    session.execute(delete(QuarantineRecord).where(QuarantineRecord.job_id == job.id))
    session.execute(delete(ProcessedRecord).where(ProcessedRecord.job_id == job.id))

    counts: dict[str, int] = defaultdict(int)
    seen: set[str] = set()
    transformations = 0
    total = 0

    for records in chunked_records(session, job, batch_size):
        total += len(records)
        for record in records:
            payload = dict(record.payload)
            changes = []

            for rule in value_rules:
                name = rule.field_name
                if name not in payload:
                    # A rule for a field this record does not carry has nothing to do.
                    continue
                original = payload[name]
                cleaned, changed = apply_operation(
                    rule.operation, rule.configuration, original, field_types.get(name, "string")
                )
                if changed:
                    payload[name] = cleaned
                    changes.append((rule, name, original, cleaned))

            if dedupe_rule is not None:
                key = duplicate_key(payload, dedupe_rule.configuration["keys"])
                if key in seen:
                    policy = dedupe_rule.configuration.get("policy", DEFAULT_POLICY)
                    classification = "QUARANTINED" if policy == "QUARANTINE_NEW" else "REJECTED"
                    # The reason names the outcome: KEEP_FIRST and REJECT_NEW both classify
                    # as REJECTED, and without this they would be indistinguishable.
                    outcome = {
                        "KEEP_FIRST": "the first record was kept",
                        "REJECT_NEW": "rejected by policy",
                        "QUARANTINE_NEW": "quarantined for review",
                    }[policy]
                    reason = (
                        "duplicates an earlier record on: "
                        + ", ".join(dedupe_rule.configuration["keys"])
                        + " — "
                        + outcome
                    )[:MAX_REASON_CHARS]
                    # Every duplicate gets a row, whatever the policy: the spec says do not
                    # silently discard, and a row that vanishes cannot be told from one
                    # that was never processed.
                    session.add(
                        ProcessedRecord(
                            raw_record_id=record.id,
                            dataset_id=dataset.id,
                            job_id=job.id,
                            processed_payload=payload,
                            classification=classification,
                            reason=reason,
                        )
                    )
                    session.add(
                        QuarantineRecord(
                            raw_record_id=record.id,
                            job_id=job.id,
                            reason=reason,
                        )
                    )
                    if policy == "KEEP_FIRST":
                        counts["dropped"] += 1
                    counts[classification.lower()] += 1
                    continue
                seen.add(key)

            issues = validators.validate_record(payload, fields) + cross_rules.check(payload, rules)
            errors = [issue for issue in issues if issue.severity == SEVERITY_ERROR]
            if errors:
                # Cleaned and still wrong: a person has to look, so it is not silently kept.
                classification = "QUARANTINED"
                reason = "fails validation on: " + ", ".join(
                    f"{issue.field_name} ({issue.error_code})" for issue in errors
                )
            elif changes:
                classification = "CORRECTED"
                reason = ""
            else:
                classification = "VALID"
                reason = ""

            session.add(
                ProcessedRecord(
                    raw_record_id=record.id,
                    dataset_id=dataset.id,
                    job_id=job.id,
                    processed_payload=payload,
                    classification=classification,
                    reason=reason[:MAX_REASON_CHARS],
                )
            )
            if classification == "QUARANTINED":
                session.add(
                    QuarantineRecord(
                        raw_record_id=record.id,
                        job_id=job.id,
                        reason=reason[:MAX_REASON_CHARS],
                    )
                )
            counts[classification.lower()] += 1

            for rule, name, original, cleaned in changes:
                session.add(
                    TransformationLog(
                        raw_record_id=record.id,
                        job_id=job.id,
                        field_name=name,
                        original_value=original,
                        corrected_value=cleaned,
                        rule_id=rule.id,
                    )
                )
                transformations += 1

        session.commit()

    return {
        "job_id": str(job.id),
        "total_records": total,
        "valid": counts["valid"],
        "corrected": counts["corrected"],
        "quarantined": counts["quarantined"],
        "rejected": counts["rejected"],
        "dropped": counts["dropped"],
        "transformations": transformations,
    }


def process_job(session: Session, job: IngestionJob, batch_size: int | None = None) -> dict:
    if job.status not in PROCESSABLE_STATUSES:
        raise ServiceError("JOB_NOT_READY", "this job has not finished validation", 409)
    dataset = session.get(Dataset, job.dataset_id)
    if dataset is None:
        raise ServiceError("DATASET_NOT_FOUND", "no dataset with that id", 404)
    if dataset.status == "ARCHIVED":
        # Archived is frozen everywhere else — no new schema, no new rule, no new upload —
        # and processing rewrites the derived rows, so it is refused here too.
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)
    return _clean(session, job, dataset, batch_size)


def summary(session: Session, job: IngestionJob) -> dict:
    rows = session.scalars(
        select(ProcessedRecord.classification).where(ProcessedRecord.job_id == job.id)
    ).all()
    by_classification: dict[str, int] = defaultdict(int)
    for classification in rows:
        by_classification[classification] += 1
    transformations = len(
        session.scalars(
            select(TransformationLog.id).where(TransformationLog.job_id == job.id)
        ).all()
    )
    return {
        "processed": len(rows),
        "by_classification": dict(by_classification),
        "transformations": transformations,
    }

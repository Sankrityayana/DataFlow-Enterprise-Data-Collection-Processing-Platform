# Database design

PostgreSQL. UUID primary keys, foreign keys enforced, JSONB only for record payloads.

## Implemented tables

<!-- implemented-tables -->
- `users`
- `refresh_tokens`
- `datasets`
- `dataset_schemas`
- `dataset_permissions`
- `ingestion_jobs`
- `raw_records`
- `idempotency_keys`
- `validation_issues`
- `audit_logs`
- `cleaning_rules`
- `processed_records`
- `transformation_logs`
- `quarantine_records`
- `exports`
<!-- /implemented-tables -->

This block is checked against the SQLAlchemy metadata on every test run, so it cannot drift.

## Planned tables

| Table | Purpose |
|---|---|
| `users` | accounts, role, active flag |
| `refresh_tokens` | rotation and revocation state — the spec requires revocation, and revocation needs a row |
| `datasets` | registered datasets, owner, status |
| `dataset_schemas` | versioned field definitions, unique on `(dataset_id, version)` |
| `dataset_permissions` | who may read or write a dataset — "permitted datasets" is undefined without it |
| `ingestion_jobs` | one row per submission, status, counters, timings |
| `raw_records` | original payload, untouched, with row number and reference |
| `processed_records` | cleaned payload, classification `VALID` or `CORRECTED` |
| `validation_issues` | one row per field-level problem, with error code and severity |
| `cleaning_rules` | rule per dataset and field, with order and schema version |
| `transformation_logs` | original value, corrected value, rule, job |
| `quarantine_records` | records needing investigation, with review status |
| `exports` | export requests, format, classification, storage reference |
| `idempotency_keys` | replay protection for ingestion requests |
| `audit_logs` | who did what, to which resource |

## Relationships

```text
users 1---N datasets 1---N dataset_schemas
                 |        1---N ingestion_jobs 1---N raw_records
                 |                                     |---1 processed_records
                 |                                     |---N validation_issues
                 |                                     |---N transformation_logs
                 |                                     |---1 quarantine_records
                 |        1---N cleaning_rules
                 |        1---N dataset_permissions
                 |        1---N exports
users 1---N refresh_tokens
users 1---N audit_logs
```

## Constraints that carry meaning

| Constraint | Why |
|---|---|
| `dataset_schemas (dataset_id, version)` unique | two schema versions with one number is unrecoverable |
| `ingestion_jobs.status` restricted | a job in an invented state breaks the worker's claim query |
| `cleaning_rules` ordered per field | two rules on one field applied in database order is non-deterministic |
| `idempotency_keys (user_id, key)` unique | the replay guard |
| `raw_records` immutable | traceability: a correction creates a new row, never an edit |

## Indexes

`users.email`, `datasets.owner_id`, `dataset_schemas.dataset_id`, `ingestion_jobs.dataset_id`,
`ingestion_jobs.status`, `raw_records.job_id`, `raw_records.dataset_id`,
`validation_issues.job_id`, `quarantine_records.status`, `exports.dataset_id`.

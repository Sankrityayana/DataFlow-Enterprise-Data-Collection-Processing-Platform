# API specification

Generated from the running application. Regenerate with
`python backend/scripts/dump_openapi.py` rather than editing by hand.

Version 0.1.0.

Every response uses one envelope:

```json
{"success": true, "data": {}, "message": ""}
{"success": false, "error": {"code": "", "message": "", "field": null}}
```

Writes are cookie-authenticated and require an `X-CSRF-Token` header matching the
`csrf_token` cookie.

## `/api/v1/audit-logs`

- **GET** — List Audit Logs
  - query `entity_type`
  - query `entity_id`
  - query `action`
  - query `limit`
  - query `offset`

## `/api/v1/auth/login`

- **POST** — Login
  - body `application/json`

## `/api/v1/auth/logout`

- **POST** — Logout

## `/api/v1/auth/me`

- **GET** — Me

## `/api/v1/auth/refresh`

- **POST** — Refresh

## `/api/v1/auth/register`

- **POST** — Register
  - body `application/json`

## `/api/v1/cleaning-rules/{rule_id}`

- **DELETE** — Delete Rule
  - query `rule_id`
- **PATCH** — Update Rule
  - query `rule_id`
  - body `application/json`

## `/api/v1/dashboard`

- **GET** — Dashboard

## `/api/v1/datasets`

- **GET** — List Datasets
  - query `search`
  - query `status`
  - query `limit`
  - query `offset`
- **POST** — Create Dataset
  - body `application/json`

## `/api/v1/datasets/{dataset_id}`

- **GET** — Get Dataset
  - query `dataset_id`
- **PATCH** — Update Dataset
  - query `dataset_id`
  - body `application/json`

## `/api/v1/datasets/{dataset_id}/archive`

- **POST** — Archive Dataset
  - query `dataset_id`

## `/api/v1/datasets/{dataset_id}/cleaning-rules`

- **GET** — List Rules
  - query `dataset_id`
- **POST** — Create Rule
  - query `dataset_id`
  - body `application/json`

## `/api/v1/datasets/{dataset_id}/exports`

- **POST** — Create Export
  - query `dataset_id`
  - body `application/json`

## `/api/v1/datasets/{dataset_id}/ingestions/records`

- **POST** — Ingest Records
  - query `dataset_id`
  - query `x-idempotency-key`
  - body `application/json`

## `/api/v1/datasets/{dataset_id}/ingestions/upload`

- **POST** — Upload File
  - query `dataset_id`
  - query `x-idempotency-key`
  - body `multipart/form-data`

## `/api/v1/datasets/{dataset_id}/permissions`

- **POST** — Grant Permission
  - query `dataset_id`
  - body `application/json`

## `/api/v1/datasets/{dataset_id}/permissions/{user_id}`

- **DELETE** — Revoke Permission
  - query `dataset_id`
  - query `user_id`

## `/api/v1/datasets/{dataset_id}/processed-records`

- **GET** — List Processed Records
  - query `dataset_id`
  - query `classification`
  - query `job_id`
  - query `limit`
  - query `offset`

## `/api/v1/datasets/{dataset_id}/profile`

- **GET** — Dataset Profile
  - query `dataset_id`

## `/api/v1/datasets/{dataset_id}/quality-report`

- **GET** — Dataset Quality Report
  - query `dataset_id`

## `/api/v1/datasets/{dataset_id}/records`

- **GET** — List Records
  - query `dataset_id`
  - query `status`
  - query `job_id`
  - query `limit`
  - query `offset`

## `/api/v1/datasets/{dataset_id}/records/{record_id}`

- **GET** — Get Record
  - query `dataset_id`
  - query `record_id`

## `/api/v1/datasets/{dataset_id}/schemas`

- **GET** — List Schemas
  - query `dataset_id`
- **POST** — Create Schema
  - query `dataset_id`
  - body `application/json`

## `/api/v1/datasets/{dataset_id}/schemas/{version}`

- **GET** — Get Schema
  - query `dataset_id`
  - query `version`

## `/api/v1/exports`

- **GET** — List Exports
  - query `dataset_id`
  - query `limit`
  - query `offset`

## `/api/v1/exports/{export_id}`

- **GET** — Get Export
  - query `export_id`

## `/api/v1/exports/{export_id}/download`

- **GET** — Download Export
  - query `export_id`

## `/api/v1/health`

- **GET** — Health

## `/api/v1/ingestions`

- **GET** — List Ingestions
  - query `dataset_id`
  - query `limit`
  - query `offset`

## `/api/v1/ingestions/{job_id}`

- **GET** — Get Ingestion
  - query `job_id`

## `/api/v1/ingestions/{job_id}/issues`

- **GET** — List Issues
  - query `job_id`
  - query `severity`
  - query `limit`
  - query `offset`

## `/api/v1/ingestions/{job_id}/process`

- **POST** — Process Ingestion
  - query `job_id`

## `/api/v1/ingestions/{job_id}/progress`

- **GET** — Job Progress
  - query `job_id`

## `/api/v1/ingestions/{job_id}/report`

- **GET** — Job Report
  - query `job_id`

## `/api/v1/ingestions/{job_id}/transformations`

- **GET** — List Transformations
  - query `job_id`
  - query `limit`
  - query `offset`

## `/api/v1/quarantine`

- **GET** — List Quarantine
  - query `status`
  - query `dataset_id`
  - query `job_id`
  - query `limit`
  - query `offset`

## `/api/v1/quarantine/{quarantine_id}`

- **GET** — Get Quarantine
  - query `quarantine_id`

## `/api/v1/quarantine/{quarantine_id}/correct`

- **POST** — Correct Quarantine
  - query `quarantine_id`
  - body `application/json`

## `/api/v1/quarantine/{quarantine_id}/reject`

- **POST** — Reject Quarantine
  - query `quarantine_id`

## `/api/v1/quarantine/{quarantine_id}/retry`

- **POST** — Retry Quarantine
  - query `quarantine_id`

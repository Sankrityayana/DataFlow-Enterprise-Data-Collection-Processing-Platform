# DataFlow

Enterprise data collection, validation and processing platform. Upload CSV or JSON, or push
records through the REST API; the platform validates every record against a versioned schema,
records each problem it finds, and keeps the original bytes so nothing is lost.

Status: **phases 1 to 8 complete** — authentication, datasets and schemas, ingestion,
validation, profiling, cleaning, the background worker, quarantine, exports and the
quality dashboard. Deployment and the demo dataset are next.

## Problem

Teams receive spreadsheets and API pushes from other systems. The data is close to correct and
almost never entirely correct: a column is missing, a date is in the wrong format, an amount is
negative, two rows share an id. Finding that by hand does not scale, and finding it late means
reporting on numbers nobody can defend.

DataFlow takes the file, keeps the original, checks every record against a contract the team
declares, and tells them exactly what is wrong, where, and what the original value was.

## Features

| Area | State |
|---|---|
| Authentication | Cookie sessions, rotation, revocation, three roles, CSRF on every write |
| Datasets | Create, list, update, archive; per-dataset permissions |
| Schemas | Versioned and immutable; published versions are never edited |
| Ingestion | CSV, JSON and REST records; idempotency keys; size and row caps |
| Validation | Required, type, format, range, length, allowed set, uniqueness, four cross-field rules |
| Reporting | Per-job issue list and a report whose counts reconcile with it |
| Audit trail | Every dataset, schema and ingestion action recorded with its actor |
| Profiling | Column statistics, missing rates, duplicates, observed types |
| Cleaning | Eight operations, four cross-field rules, transformation log |
| Worker | Postgres-backed queue, batched processing, progress endpoint |
| Quarantine | Rejected records held for review; correct, retry or reject them |
| Exports | CSV and JSON downloads with formula-safe cells |
| Quality report | Completeness, validity, duplicate and correction rates with denominators |

## Architecture

```
Next.js frontend  ──►  FastAPI  ──►  PostgreSQL
                          │
                          ├──►  Supabase Storage (raw uploads)
                          └──►  processors/ (parsing, validation)
```

The backend is a modular monolith: routes are thin, services hold the rules, processors are pure
functions over data with no database access. `services/access.py` is the single gate every
dataset read and write passes through.

Full detail in [`docs/architecture.md`](docs/architecture.md) and
[`docs/database-design.md`](docs/database-design.md).

## Technology

FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, Pydantic 2, Argon2, Next.js 15, TypeScript,
Tailwind, pytest, Ruff, GitHub Actions.

## Ingestion workflow

1. Choose a dataset that has a published schema.
2. Upload a `.csv` or `.json` file, or `POST` records to `/datasets/{id}/ingestions/records`.
3. The raw bytes are stored, one `raw_records` row is written per record, and the job is created.
4. Validation runs against the schema version recorded on the job.
5. The job ends `COMPLETED` or `COMPLETED_WITH_ERRORS`, and every problem is a row you can read.

Send `X-Idempotency-Key` with any submission: replaying it returns the original job instead of
duplicating the data.

## Validation workflow

Declare fields and rules in a schema version:

```json
{
  "fields": [
    {"name": "record_id", "type": "integer", "required": true, "unique": true},
    {"name": "email", "type": "email", "required": true},
    {"name": "start", "type": "date"},
    {"name": "end", "type": "date"}
  ],
  "rules": [
    {"type": "date_order", "fields": ["start", "end"]}
  ]
}
```

A record with any `ERROR` is `INVALID` and counted as rejected; an undeclared column is a
`WARNING` and the record is still kept. Only ISO 8601 dates pass validation — alternate formats
are a cleaning concern, so they are rejected here rather than silently reordered.

## Installation

```bash
git clone https://github.com/Sankrityayana/DataFlow-Enterprise-Data-Collection-Processing-Platform.git
cd DataFlow-Enterprise-Data-Collection-Processing-Platform

python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cp .env.example .env          # then fill in the values

PYTHONPATH=backend python -m alembic -c backend/alembic.ini upgrade head
PYTHONPATH=backend python -m uvicorn app.main:app --app-dir backend --reload

cd frontend && npm ci && npm run dev
```

## Environment

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development`, `production` or `test` |
| `DATABASE_URL` | Pooled Postgres connection string |
| `DATABASE_URL_DIRECT` | Direct connection, used by Alembic |
| `JWT_SECRET` | Signs access tokens; at least 32 characters |
| `API_TOKEN` | Service token for machine callers |
| `CORS_ORIGINS` | JSON list of allowed frontend origins |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET` | Object storage; blank means local disk |
| `STORAGE_ROOT` | Local storage directory when Supabase is not configured |

Secrets are never committed. The first admin is created with `python backend/scripts/seed_admin.py`,
not by an open endpoint.

## API

[`docs/api-specification.md`](docs/api-specification.md) is generated from the running app, and
`/docs` serves the interactive OpenAPI page. Responses share one envelope:

```json
{"success": true, "data": {}, "message": ""}
{"success": false, "error": {"code": "", "message": "", "field": null}}
```

## Testing

```bash
cd backend
python -m pytest
python -m coverage run --branch -m pytest && python -m coverage report
ruff check . && ruff format --check .
```

Over 300 tests, 100% branch coverage over `app/`, and a mutation round per phase: deliberately
breaking the code to confirm the suite notices.

## Example dataset

`datasets/sample/` holds the demonstration data. The full 10,000-row set with seeded defects
arrives with the cleaning phase.

## Security

Cookie sessions with rotation and revocation, Argon2id password hashing, CSRF on every write,
role checks and per-dataset permissions on every route, upload size and row caps, no stack
traces to clients, and an audit trail for every data-changing action.

## Limitations

- Rate limiting is in-process, so it holds for one instance only.
- Uniqueness is checked within a batch, not across past batches.
- A job is queued on upload and processed by the worker; `python -m app.worker` runs it.
- The Supabase storage adapter is tested against a mocked HTTP client, never a live bucket.
- Validation and ingestion run in one request, so a very large file holds that request open.
- Development commits go directly to `main`; see the deviation note in `docs/architecture.md`.

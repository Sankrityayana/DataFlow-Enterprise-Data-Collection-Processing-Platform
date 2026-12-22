# DataFlow

Enterprise data collection, validation and processing platform. Upload CSV or JSON, or push
records through the REST API; the platform validates against a versioned schema, profiles,
cleans, quarantines what cannot be fixed, and exports what can be trusted.

Status: **phase 1 of 9** — foundation only. Nothing ingests data yet.

## Stack

FastAPI, SQLAlchemy, Alembic, PostgreSQL, Pandas, Next.js, TypeScript, pytest, Ruff.

## Running it

```bash
cp .env.example .env        # fill the four required values
pip install -r backend/requirements-dev.txt
python -m alembic -c backend/alembic.ini upgrade head
python -m uvicorn app.main:app --app-dir backend --reload
```

Frontend, in a second terminal:

```bash
cd frontend && npm install && npm run dev
```

Health check: `curl localhost:8000/api/v1/health`.

## What this cannot do yet

- No authentication — every endpoint is open until phase 2.
- No ingestion, validation, cleaning or export; those are phases 3 to 8.
- No file storage wired up; Supabase Storage arrives with ingestion.
- Nothing has run against PostgreSQL from the build environment. The migration compiles
  for PostgreSQL and applies to a fresh SQLite database; the first real run is the
  operator's.
- The worker does not exist yet, so there is no background processing.

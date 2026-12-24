# Architecture

## Style

A modular monolith: one deployable backend, one frontend, one PostgreSQL database, one
worker that runs inside the API process.

## Layers, and what each is allowed to know

| Layer | Holds | Must not |
|---|---|---|
| `api/` | routes, dependencies, HTTP translation | contain business rules or SQL |
| `services/` | the rules — validation, cleaning, permissions, job control | import FastAPI |
| `repositories/` | database queries | decide policy |
| `processors/` | pure functions over records — parse, validate, clean, profile | touch the database or HTTP |
| `workers/` | claiming and running jobs | be importable by a route |

The boundary that matters: a service must be callable in a test without an HTTP client or a
running server. Everything in `processors/` is a pure function so the validation and
cleaning rules can be tested in milliseconds.

## Request path

```text
browser -> Next.js (Vercel) -> /api/* rewrite -> FastAPI (Render) -> services -> repositories -> PostgreSQL
                                                                              -> Supabase Storage
```

The rewrite makes the API same-origin, so the session cookie stays first-party and the
browser does not block it.

## Processing path

```text
upload -> storage -> ingestion_jobs (QUEUED) -> worker claims job
       -> raw_records (original payload, never modified)
       -> validate -> profile -> clean -> re-validate -> deduplicate -> classify
       -> processed_records (VALID | CORRECTED) or quarantine_records
       -> quality report -> export
```

Raw payloads are written before any processing, so a failed job never loses the input.

## Deliberate trade-offs

| Decision | Reason |
|---|---|
| Worker runs in the API process | the free hosting tier has no background workers; the queue is still real, claimed with `FOR UPDATE SKIP LOCKED` |
| PostgreSQL as the queue | one fewer service; a portfolio-scale queue does not justify Redis |
| JSONB for payloads, columns for metadata | flexible records, but searchable and indexed where it matters |
| 15 tables, not the 12 specified | `refresh_tokens`, `dataset_permissions` and `idempotency_keys` each store state a stated requirement needs |


## Deviation from the specification's git workflow

The specification asks for `main`, `develop`, feature branches and a pull request per feature.
This repository commits each completed phase directly to `main`, and CI runs on push rather than
on pull request.

The reason is that the project is built by one person working in reviewed phases: each phase is
tested, reviewed and approved before it is committed, so a branch would add a merge step without
adding a reviewer. The cost is a history without pull-request discussion, which is recorded here
rather than left for a reader to notice.


## Tests run on SQLite; production runs on Postgres

The suite runs against an in-memory SQLite database because it is fast and needs no
service. SQLite does not enforce foreign keys, ignores `VARCHAR(n)`, and does not run
`ON DELETE SET NULL`, so a write that Postgres would reject can pass every test.

Three guards close that gap:

- `app/database/guards.py` refuses any string longer than its column on flush, so an
  over-long value fails in tests the way it would fail in production.
- Services check referenced ids explicitly instead of trusting an `IntegrityError`.
- A `backend-postgres` CI job runs the same suite against `postgres:16`.

`tests/test_structural.py` keeps two rules visible: every table must have a route that
reads it or a stated reason it does not, and every `String(n)` column must have a recorded
decision about how it is kept inside its width.

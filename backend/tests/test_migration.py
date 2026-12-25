import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
POSTGRES = "postgresql+psycopg://user:pw@host:5432/db"


def run_alembic(*args, database_url: str, app_env: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "APP_ENV": app_env,
        "DATABASE_URL": database_url,
        "DATABASE_URL_DIRECT": database_url,
    }
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )


def test_migration_compiles_to_postgres_ddl():
    result = run_alembic("upgrade", "head", "--sql", database_url=POSTGRES, app_env="development")
    assert result.returncode == 0, result.stderr
    sql = result.stdout
    assert "CREATE TABLE users" in sql
    assert "CREATE TABLE refresh_tokens" in sql
    assert "CREATE UNIQUE INDEX ix_refresh_tokens_token_hash" in sql
    assert "CREATE TABLE datasets" in sql
    assert "CREATE TABLE dataset_schemas" in sql
    assert "CREATE TABLE dataset_permissions" in sql
    assert "JSONB" in sql
    assert "CREATE TABLE ingestion_jobs" in sql
    assert "CREATE TABLE raw_records" in sql
    assert "CREATE TABLE idempotency_keys" in sql
    assert "CREATE TABLE validation_issues" in sql
    assert "CREATE TABLE audit_logs" in sql
    assert "CREATE TABLE cleaning_rules" in sql
    assert "CREATE TABLE processed_records" in sql
    assert "CREATE TABLE quarantine_records" in sql
    assert "CREATE TABLE exports" in sql
    assert "CREATE TABLE transformation_logs" in sql
    assert "ADD COLUMN validation_status VARCHAR(10)" in sql
    assert "ADD COLUMN schema_version INTEGER" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql
    assert "AUTOINCREMENT" not in sql


def test_migration_applies_to_an_empty_database(tmp_path):
    database = tmp_path / "fresh.db"
    result = run_alembic(
        "upgrade", "head", database_url=f"sqlite+pysqlite:///{database}", app_env="test"
    )
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute("select name from sqlite_master where type='table'")
        }
    assert {"users", "alembic_version"} <= tables


def test_role_constraint_reaches_the_database():
    result = run_alembic("upgrade", "head", "--sql", database_url=POSTGRES, app_env="development")
    assert result.returncode == 0, result.stderr
    assert "ck_users_role_allowed" in result.stdout

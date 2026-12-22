import pytest
from pydantic import ValidationError

from app.core.settings import Settings

VALID = {
    "database_url": "postgresql+psycopg://user:pw@host:5432/db",
    "jwt_secret": "k" * 32,
    "api_token": "a" * 16,
    "cors_origins": ["http://localhost:3000"],
}


def build(**overrides):
    return Settings(_env_file=None, **{**VALID, **overrides})


@pytest.mark.parametrize(
    ("field", "variable"),
    [
        ("database_url", "DATABASE_URL"),
        ("jwt_secret", "JWT_SECRET"),
        ("api_token", "API_TOKEN"),
        ("cors_origins", "CORS_ORIGINS"),
    ],
)
def test_each_required_setting_is_mandatory(monkeypatch, field, variable):
    monkeypatch.delenv(variable, raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{k: v for k, v in VALID.items() if k != field})


def test_postgres_url_is_accepted():
    assert build().database_url.startswith("postgresql+psycopg://")


def test_sqlite_is_rejected_outside_tests():
    with pytest.raises(ValidationError, match="PostgreSQL"):
        build(app_env="development", database_url="sqlite+pysqlite:///:memory:")


def test_sqlite_is_allowed_in_tests():
    assert build(app_env="test", database_url="sqlite+pysqlite:///:memory:").app_env == "test"


def test_jwt_secret_below_the_floor_is_rejected():
    # Literal 31: asserting against the constant cannot detect the constant changing.
    with pytest.raises(ValidationError, match="jwt_secret"):
        build(jwt_secret="k" * 31)


def test_jwt_secret_at_the_floor_is_accepted():
    assert build(jwt_secret="k" * 32).jwt_secret


def test_api_token_below_the_floor_is_rejected():
    with pytest.raises(ValidationError, match="api_token"):
        build(api_token="t" * 15)


def test_api_token_at_the_floor_is_accepted():
    assert build(api_token="t" * 16).api_token


def test_empty_cors_list_is_rejected():
    with pytest.raises(ValidationError, match="cors_origins"):
        build(cors_origins=[])


def test_wildcard_cors_is_rejected():
    with pytest.raises(ValidationError, match="cors_origins"):
        build(cors_origins=["*"])


def test_migration_url_prefers_the_direct_connection():
    settings = build(database_url_direct="postgresql+psycopg://direct:5432/db")
    assert settings.migration_url.endswith("direct:5432/db")


def test_migration_url_falls_back_to_the_pooler():
    assert build().migration_url == VALID["database_url"]

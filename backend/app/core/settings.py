from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32
MIN_TOKEN_LENGTH = 16
POSTGRES_PREFIXES = ("postgresql+psycopg://", "postgresql://")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    database_url: str
    database_url_direct: str = ""
    api_token: str
    jwt_secret: str
    cors_origins: list[str]

    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "dataflow"
    storage_root: str = "var/storage"
    log_level: str = "INFO"

    upload_max_bytes: int = 10 * 1024 * 1024
    batch_size: int = 5000
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    @field_validator("database_url", "database_url_direct")
    @classmethod
    def _require_postgres(cls, value: str, info: object) -> str:
        if not value:
            return value
        # SQLite is tolerated in tests only, so a misconfigured deploy fails at boot.
        app_env = getattr(info, "data", {}).get("app_env")
        if app_env == "test" and value.startswith("sqlite"):
            return value
        if not value.startswith(POSTGRES_PREFIXES):
            raise ValueError("database URL must be a PostgreSQL URL")
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _require_long_secret(cls, value: str) -> str:
        if len(value) < MIN_SECRET_LENGTH:
            raise ValueError(f"jwt_secret must be at least {MIN_SECRET_LENGTH} characters")
        return value

    @field_validator("api_token")
    @classmethod
    def _require_long_token(cls, value: str) -> str:
        if len(value) < MIN_TOKEN_LENGTH:
            raise ValueError(f"api_token must be at least {MIN_TOKEN_LENGTH} characters")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _require_explicit_origins(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("cors_origins must list at least one origin")
        if "*" in value:
            raise ValueError("cors_origins must not allow every origin")
        return value

    @property
    def migration_url(self) -> str:
        return self.database_url_direct or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()

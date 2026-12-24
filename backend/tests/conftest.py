import os

import pytest

# Tests never touch a real database, so the scheme guard is relaxed to SQLite here.
os.environ["APP_ENV"] = "test"
# An external DATABASE_URL (a Postgres service in CI) is honoured; the default is SQLite.
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "s" * 32)
os.environ.setdefault("API_TOKEN", "t" * 16)
os.environ.setdefault("CORS_ORIGINS", '["http://localhost:3000"]')
os.environ["STORAGE_ROOT"] = "/tmp/dataflow-test-storage"


@pytest.fixture(autouse=True)
def fresh_database():
    import shutil

    from app import models  # noqa: F401
    from app.core.ratelimit import LOGIN_LIMITER
    from app.core.settings import get_settings
    from app.database.base import Base
    from app.database.session import get_engine, get_session_factory

    # Settings and the engine are cached per process, so each test starts clean.
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    shutil.rmtree("/tmp/dataflow-test-storage", ignore_errors=True)
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    LOGIN_LIMITER.reset()
    yield
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    LOGIN_LIMITER.reset()

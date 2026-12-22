import os

import pytest

# Tests never touch a real database, so the scheme guard is relaxed to SQLite here.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ.setdefault("JWT_SECRET", "s" * 32)
os.environ.setdefault("API_TOKEN", "t" * 16)
os.environ.setdefault("CORS_ORIGINS", '["http://localhost:3000"]')


@pytest.fixture(autouse=True)
def clear_caches():
    # Both are lru_cached for the process, so a test that changes env must reset them.
    from app.core.settings import get_settings
    from app.database.session import get_engine, get_session_factory

    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    yield
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()

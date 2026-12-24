from app.core.settings import get_settings
from app.database.session import get_engine

POSTGRES = "postgresql+psycopg://user:pw@host:5432/db"


def test_postgres_url_gets_a_deliberately_small_pool(monkeypatch):
    # Literal on purpose: asserting against the constant cannot detect the constant changing.
    monkeypatch.setenv("DATABASE_URL", POSTGRES)
    get_settings.cache_clear()
    get_engine.cache_clear()
    pool = get_engine().pool
    assert pool.size() == 5
    assert pool._max_overflow == 2


def test_sqlite_url_does_not_get_queue_pool_options(monkeypatch):
    # SQLite has no connection limit, so pool sizing must not be applied to it.
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    get_settings.cache_clear()
    get_engine.cache_clear()
    assert get_engine().pool.__class__.__name__ != "QueuePool"

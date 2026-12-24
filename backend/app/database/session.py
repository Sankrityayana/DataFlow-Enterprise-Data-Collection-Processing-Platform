from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.settings import get_settings
from app.database import guards  # noqa: F401

# SQLite is used for tests only and does not enforce foreign keys, so services validate
# referenced ids explicitly rather than trusting an IntegrityError.
# A free-tier Postgres caps connections, so the pool stays deliberately small.
POOL_SIZE = 5
MAX_OVERFLOW = 2


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    options: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        # One shared connection, so an in-memory database survives across threads.
        options.update(connect_args={"check_same_thread": False}, poolclass=StaticPool)
    else:
        options.update(pool_size=POOL_SIZE, max_overflow=MAX_OVERFLOW)
    return create_engine(url, **options)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, class_=Session)


def get_session() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()

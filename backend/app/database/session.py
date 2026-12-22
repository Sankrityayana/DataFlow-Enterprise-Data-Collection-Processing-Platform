from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.settings import get_settings

# A free-tier Postgres caps connections, so the pool stays deliberately small.
POOL_SIZE = 5
MAX_OVERFLOW = 2


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    options: dict = {"pool_pre_ping": True}
    if not url.startswith("sqlite"):
        options.update(pool_size=POOL_SIZE, max_overflow=MAX_OVERFLOW)
    return create_engine(url, **options)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, class_=Session)


def get_session() -> Session:
    return get_session_factory()()

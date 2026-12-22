from collections.abc import Iterator

import psycopg
from pgvector.psycopg import register_vector
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def register_vector_type(engine: Engine) -> None:
    """Teach each new psycopg connection of this engine the pgvector `vector` type. A database
    that has not been migrated yet has no such type: the connection is then left as it is."""

    @event.listens_for(engine, "connect")
    def register(dbapi_connection: psycopg.Connection, _record: object) -> None:
        try:
            register_vector(dbapi_connection)
        except psycopg.ProgrammingError:
            pass


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True)
        register_vector_type(_engine)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine())
    return _session_factory


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with get_session_factory()() as session:
        yield session

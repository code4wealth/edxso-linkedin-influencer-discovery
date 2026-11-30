from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from sqlite3 import Connection

from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry

from app.config import get_settings


def create_database_engine(database_path: Path) -> Engine:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        URL.create("sqlite+pysqlite", database=str(database_path)), hide_parameters=True
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: Connection, _record: ConnectionPoolEntry) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    return engine


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=create_database_engine(get_settings().database_path))


def get_session() -> Iterator[Session]:
    """Yield a session; callers are responsible for committing write transactions."""
    with get_session_factory()() as session:
        yield session

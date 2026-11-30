import socket
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import create_database_engine


@pytest.fixture
def block_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    def deny_network(*args: object, **kwargs: object) -> NoReturn:
        raise AssertionError("Network access is forbidden in ingestion tests")

    for name in ("socket", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        monkeypatch.setattr(socket, name, deny_network)


@pytest.fixture
def database_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "data" / "test.sqlite3"
    monkeypatch.setenv("SQLITE_DB_PATH", str(path))
    get_settings.cache_clear()
    try:
        yield path
    finally:
        get_settings.cache_clear()


@pytest.fixture
def migration_config() -> Config:
    return Config(Path(__file__).resolve().parents[1] / "alembic.ini")


@pytest.fixture
def db(database_path: Path, migration_config: Config) -> Iterator[Session]:
    command.upgrade(migration_config, "head")
    engine = create_database_engine(database_path)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()

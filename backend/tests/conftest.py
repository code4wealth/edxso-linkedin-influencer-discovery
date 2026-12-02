import socket
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import create_database_engine

# Tests supply their own settings and must never read the workspace's dotenv file.
Settings.model_config["env_file"] = None


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def api_client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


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
def fake_services(db: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from test_analysis import FakeModel

    from app.config import PROJECT_ROOT, Settings
    from app.db.session import get_session_factory
    from app.llm.client import LlmClient
    from app.pipeline import orchestrator

    monkeypatch.setenv(
        "TEST_DATASET_PATH", str(PROJECT_ROOT / "backend/data/test_dataset/dataset.json")
    )
    monkeypatch.setenv("DATA_PROVIDER_API_KEY", "")
    monkeypatch.setenv("DATA_PROVIDER_BASE_URL", "")
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    model = FakeModel()
    settings = Settings(
        _env_file=None,
        llm_base_url="https://ai.example.invalid/v1",
        llm_api_key="fixture",
        llm_model="fake",
        embedding_base_url="https://ai.example.invalid/v1",
        embedding_api_key="fixture",
        embedding_model="fake",
        llm_batch_size=5,
        llm_min_interval_seconds=0,
        explain_with_llm=False,
    )

    def client(session: Session, run_id: str) -> LlmClient:
        return LlmClient(session, run_id, settings=settings, transport=httpx.MockTransport(model))

    def deny_network(*args: object, **kwargs: object) -> NoReturn:
        raise AssertionError("Live HTTP is forbidden in interface tests")

    monkeypatch.setattr(orchestrator, "model_client", client)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", deny_network)
    yield
    get_session_factory().kw["bind"].dispose()
    get_session_factory.cache_clear()


@pytest.fixture
def db(database_path: Path, migration_config: Config) -> Iterator[Session]:
    command.upgrade(migration_config, "head")
    engine = create_database_engine(database_path)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()

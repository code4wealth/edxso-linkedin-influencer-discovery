import asyncio
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from app.config import PROJECT_ROOT, Settings, get_settings
from app.main import app
from cli import app as cli_app


def test_health_without_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "missing" / "app.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(path))

    async def request_health() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.get("/health")

    response = asyncio.run(request_health())
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert not path.parent.exists()


def test_root_redirects_to_dashboard() -> None:
    async def request_root() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.get("/")

    response = asyncio.run(request_root())
    assert response.status_code == 307
    assert response.headers["location"] == get_settings().frontend_origin


def test_settings_read_dotenv_and_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DATABASE_PATH=backend/data/custom.sqlite3\nRETENTION_DAYS=21\nPOSTS_PER_RUN=3\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.delenv("RETENTION_DAYS", raising=False)
    monkeypatch.setenv("POSTS_PER_RUN", "9")
    monkeypatch.chdir(tmp_path)

    settings = Settings(_env_file=env_file)

    assert settings.database_path == PROJECT_ROOT / "backend/data/custom.sqlite3"
    assert settings.retention_days == 21
    assert settings.posts_per_run == 9


@pytest.mark.parametrize("name", ["RETENTION_DAYS", "POSTS_PER_RUN"])
def test_settings_reject_nonpositive_values(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_cli_lists_all_commands() -> None:
    result = CliRunner().invoke(cli_app, ["--help"])
    assert result.exit_code == 0
    assert all(name in result.output for name in ("run", "export", "list-runs", "purge", "audit"))

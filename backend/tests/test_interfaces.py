import json
from datetime import timedelta
from pathlib import Path
from time import monotonic

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app.audit import audit_checks, source_findings, source_is_compliant
from app.db.models import Commenter, LlmCacheEntry, Post, PostCommentLink, Run, utc_now
from app.main import app
from app.pipeline import orchestrator
from app.pipeline.orchestrator import PipelineError, create_run, run_pipeline
from cli import app as cli_app

pytestmark = pytest.mark.usefixtures("fake_services")


def supplied_data() -> dict:
    url = "https://example.invalid/post/1"
    return {
        "posts": [{"url": url, "author_name": "Fixture", "snippet": "K12 B2B Sales"}],
        "comments": [
            {
                "post_url": url,
                "commenter_name": "Fixture",
                "comment_text": "I ran campus operations",
            }
        ],
    }


def test_api_explicit_paths_and_waiting_upload() -> None:
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert set(row["mode"] for row in client.get("/api/providers").json()) == {
            "test",
            "api",
            "supplied",
        }
        assert client.post("/api/runs", json={"mode": "test", "phrase": " x "}).status_code == 422
        assert client.post("/api/runs", json={"mode": "api"}).status_code == 400
        created = client.post("/api/runs", json={"mode": "supplied"})
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        assert client.get(path).json()["status"] == "awaiting_data"
        assert client.get(f"{path}/posts").json() == []
        assert client.post(f"{path}/supplied", json=supplied_data()).status_code == 202
        assert client.post(f"{path}/supplied", json=supplied_data()).status_code == 409
        detail = client.get(path).json()
        assert detail["data_source"] == "SUPPLIED" and detail["status"] == "completed"
        assert detail["config"]["supplied_input"] == "payload"
        assert list(detail["stage_statuses"].values()) == ["completed"] * 5
        post = client.get(f"{path}/posts").json()[0]
        assert post["comments_retrieved"] == 1 and post["expected_comment_count"] is None
        ranked = client.get(f"{path}/commenters?min_score=0&persona=other&limit=1").json()
        assert len(ranked) == 1 and ranked[0]["posts"][0]["url"] == post["url"]
        comment = ranked[0]["posts"][0]["comments"][0]
        assert comment["link_id"] and comment["comment_excerpt"] == "I ran campus operations"
        assert client.get(f"{path}/commenters?limit=0").status_code == 422
        inline = client.post(
            "/api/runs", json={"mode": "supplied", "supplied_data": supplied_data()}
        )
        assert inline.status_code == 202 and len(client.get("/api/runs").json()) == 2
        assert client.delete(path).status_code == 204 and client.get(path).status_code == 404


def test_workbench_discovery_and_export_with_configured_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import get_settings

    source = tmp_path / "curated.json"
    dataset = supplied_data()
    dataset["phrase"] = "K12 B2B Sales"
    dataset["posts"][0]["author_headline"] = "School Director contact@example.invalid"
    source.write_text(json.dumps(dataset), encoding="utf-8")
    monkeypatch.setenv("SUPPLIED_FILE_PATH", str(source))
    get_settings.cache_clear()
    with TestClient(app) as client:
        request = {"mode": "supplied", "use_configured_supplied_file": True}
        assert client.post("/api/discover", json={**request, "mode": "test"}).status_code == 422
        created = client.post("/api/discover", json=request)
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        detail = client.get(path).json()
        assert detail["status"] == "completed"
        assert detail["config"]["supplied_input"] == "configured_file"
        assert client.get(f"{path}/posts").json()[0]["author_headline"] == "School Director"
        for output in ("csv", "json"):
            download = client.get(f"{path}/export", params={"format": output})
            legacy = client.get(f"{path}/export.{output}")
            assert download.status_code == 200
            assert download.headers["Content-Disposition"] == legacy.headers["Content-Disposition"]
            assert download.content == legacy.content


def test_supplied_adapter_rejects_explicit_test_provenance() -> None:
    from app.providers.base import ProviderDataError
    from app.providers.supplied_provider import SuppliedProvider

    for mark in ("dataset", "post", "comment"):
        source = {"phrase": "K12 B2B Sales", **supplied_data()}
        record = source if mark == "dataset" else source[f"{mark}s"][0]
        record["data_source"] = "LABELED_TEST_DATASET"
        with pytest.raises(ProviderDataError, match="Labeled synthetic data must use test mode"):
            SuppliedProvider(source).discover_posts("K12 B2B Sales")


def test_pipeline_atomic_failure_and_no_payload_leak(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("UNTRUSTED FULL COMMENT")

    run_id = create_run(db, "K12 B2B Sales", "test")
    monkeypatch.setattr(orchestrator, "rank_run", fail)
    with pytest.raises(PipelineError, match="Pipeline could not complete"):
        run_pipeline(db, run_id=run_id)
    run = db.get(Run, run_id)
    assert run.status == "failed" and run.stage_statuses["ranking"] == "failed"
    assert "UNTRUSTED" not in str(run.warnings_json)
    for table in (Post, Commenter, PostCommentLink, LlmCacheEntry):
        assert db.scalar(select(func.count()).select_from(table)) == 0


def test_cli_runs_and_audits_then_purges(db: Session) -> None:
    runner = CliRunner()
    started = monotonic()
    run = runner.invoke(cli_app, ["run", "--mode", "test", "--top", "5"])
    assert run.exit_code == 0, run.output
    assert monotonic() - started < 120
    assert "LABELED_TEST_DATASET" in run.output and "Posts: 5" in run.output
    run_id = db.scalars(select(Run.id)).one()
    assert run_id in runner.invoke(cli_app, ["list-runs"]).output
    resume = runner.invoke(cli_app, ["run", "--resume", run_id, "--top", "1"])
    assert resume.exit_code == 0 and "Model calls: 0" in resume.output
    clean = runner.invoke(cli_app, ["audit"])
    assert clean.exit_code == 0, clean.output
    person = db.scalars(select(Commenter).where(Commenter.rank == 1)).one()
    person.headline, person.rank = "Contact fake@example.invalid or 555-1212", 99
    db.commit()
    result = runner.invoke(cli_app, ["audit"])
    assert result.exit_code == 1
    assert (
        "BLOCKER | Ranks contiguous" in result.output
        and "BLOCKER | No emails or phones" in result.output
    )
    assert "fake@example.invalid" not in result.output
    deleted = runner.invoke(cli_app, ["purge", "--run-id", run_id])
    assert deleted.exit_code == 0 and "Deleted runs: 1" in deleted.output
    for table in (Run, Post, Commenter, PostCommentLink, LlmCacheEntry):
        assert db.scalar(select(func.count()).select_from(table)) == 0


def test_audit_and_age_purge(db: Session, tmp_path: Path) -> None:
    backend = tmp_path / "backend"
    app_folder = backend / "app"
    app_folder.mkdir(parents=True)
    (backend / "pyproject.toml").write_text("[project]\ndependencies = []", encoding="utf-8")
    code = app_folder / "sample.py"
    code.write_text("import playwright", encoding="utf-8")
    assert not source_is_compliant(tmp_path)
    code.write_text('from httpx import get\nget("https://www.linkedin.com/feed")', encoding="utf-8")
    assert not source_is_compliant(tmp_path)
    code.write_text('import logging\nlogging.info(f"{response.text}")', encoding="utf-8")
    findings = source_findings(tmp_path)
    assert any(
        not f.passed and f.location == "backend/app/sample.py:2" and "logging" in f.name
        for f in findings
    )

    run_id = create_run(db, "K12 B2B Sales", "supplied", awaiting_data=True)
    row = db.get(Run, run_id)
    row.created_at = utc_now() - timedelta(days=8)
    db.add(Commenter(run_id=run_id, identity_key="orphan", display_name="Fixture"))
    db.commit()
    assert not next(check for check in audit_checks(db) if "orphan" in check.name).passed
    row.created_at = utc_now() - timedelta(days=365001)
    db.commit()
    assert next(check for check in audit_checks(db) if "past retention" in check.name).warning
    with TestClient(app) as client:
        assert client.post("/api/purge", json={"older_than_days": 7}).json() == {"deleted": 1}

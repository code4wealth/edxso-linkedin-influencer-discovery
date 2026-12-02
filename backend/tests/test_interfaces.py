import csv
import json
from datetime import timedelta
from pathlib import Path
from time import monotonic

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

import cli
from app.audit import audit_checks, source_findings, source_is_compliant
from app.config import Settings, get_settings
from app.db.models import Commenter, LlmCacheEntry, Post, PostCommentLink, Run, utc_now
from app.llm.client import LlmClient
from app.pipeline import orchestrator
from app.pipeline.orchestrator import PipelineError, create_run, run_pipeline
from app.providers.api_provider import ApiProvider
from app.routes import runs as run_routes
from cli import app as cli_app

pytestmark = pytest.mark.usefixtures("fake_services")
NO_MATCH = "No posts in this dataset match this phrase. Use Supplied URLs or Live API mode."


def supplied_data() -> dict:
    url = "https://example.invalid/post/1"
    return {
        "posts": [{"url": url, "author_name": "Test Persona A", "snippet": "K12 B2B Sales"}],
        "comments": [
            {
                "post_url": url,
                "commenter_name": "Test Persona B",
                "comment_text": "I ran campus operations",
            }
        ],
    }


@pytest.mark.anyio
async def test_api_explicit_paths_and_waiting_upload(api_client: httpx.AsyncClient) -> None:
    payload = supplied_data()
    payload["posts"][0]["snippet"] += " post-contact@example.invalid 555-0101"
    payload["comments"][0]["comment_text"] += " reply-contact@example.invalid 555-0102"
    async with api_client as client:
        assert (await client.get("/health")).json() == {"status": "ok"}
        assert {
            row["data_source"]: row["data_source_label"]
            for row in (await client.get("/api/providers")).json()
        } == {
            "LABELED_TEST_DATASET": "Labeled test dataset (synthetic, not real LinkedIn data)",
            "SUPPLIED": "User-supplied export",
            "API": "Licensed provider data",
        }
        invalid = await client.post("/api/runs", json={"mode": "test", "phrase": " x "})
        assert invalid.status_code == 422
        assert (await client.post("/api/runs", json={"mode": "api"})).status_code == 400
        created = await client.post("/api/runs", json={"mode": "supplied"})
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        assert (await client.get(path)).json()["status"] == "awaiting_data"
        assert (await client.get(f"{path}/posts")).json() == []
        assert (await client.post(f"{path}/supplied", json=payload)).status_code == 202
        assert (await client.post(f"{path}/supplied", json=supplied_data())).status_code == 409
        detail = (await client.get(path)).json()
        assert detail["data_source"] == "SUPPLIED" and detail["status"] == "completed"
        assert detail["data_source_label"] == "User-supplied export"
        assert detail["config"]["supplied_input"] == "payload"
        assert list(detail["stage_statuses"].values()) == ["completed"] * 5
        post = (await client.get(f"{path}/posts")).json()[0]
        assert post["snippet"] == "K12 B2B Sales"
        assert post["comments_retrieved"] == 1 and post["expected_comment_count"] is None
        assert post["comment_completeness"] == "completeness unverified"
        assert any("completeness unverified" in warning for warning in detail["warnings"])
        ranked = (await client.get(f"{path}/commenters?min_score=0&persona=other&limit=1")).json()
        assert len(ranked) == 1 and ranked[0]["posts"][0]["url"] == post["url"]
        comment = ranked[0]["posts"][0]["comments"][0]
        assert comment["link_id"] and comment["comment_excerpt"] == "I ran campus operations"
        for format_ in ("csv", "json"):
            export = await client.get(f"{path}/export.{format_}")
            assert export.status_code == 200
            assert not any(
                raw in export.text for raw in ("-contact@example.invalid", "555-0101", "555-0102")
            )
        assert (await client.get(f"{path}/commenters?limit=0")).status_code == 422
        inline = await client.post(
            "/api/runs", json={"mode": "supplied", "supplied_data": supplied_data()}
        )
        assert inline.status_code == 202 and len((await client.get("/api/runs")).json()) == 2
        assert (await client.delete(path)).status_code == 204
        assert (await client.get(path)).status_code == 404


@pytest.mark.anyio
async def test_vendor_completeness_and_missing_links_reach_api_and_exports(
    monkeypatch: pytest.MonkeyPatch, api_client: httpx.AsyncClient
) -> None:
    cases = {
        "matched": (2, 2, "matches reported count"),
        "fewer": (1, 3, "fewer than reported"),
        "more": (2, 1, "more than reported"),
        "unknown": (0, None, "completeness unverified"),
        "zero": (0, 0, "matches reported count"),
        "cutoff": (1, 1, "completeness unverified"),
    }

    def vendor(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "posts": [
                        {
                            "url": f"https://example.invalid/post/{label}",
                            "author_name": "Synthetic Author",
                            "snippet": "K12 B2B Sales",
                        }
                        for label in cases
                    ]
                },
            )
        label = request.url.params["post_url"].rsplit("/", 1)[-1]
        count, reported, _ = cases[label]
        body = {
            "comments": [
                {
                    "commenter_name": f"Synthetic {label} commenter",
                    "comment_text": "Fixture",
                    "commenter_provider_id": f"fixture-{label}",
                }
            ]
            * count,
            "total": reported,
        }
        if label == "cutoff":
            body["next_cursor"] = "fixture-cutoff"
        return httpx.Response(200, json=body)

    provider = ApiProvider(
        Settings(
            _env_file=None,
            data_provider_base_url="https://vendor.example.invalid/v1",
            data_provider_api_key="fixture-key",
            data_provider_max_pages=1,
            data_provider_field_mapping={"comments": {"_total": "total"}},
        ),
        transport=httpx.MockTransport(vendor),
    )
    monkeypatch.setattr(run_routes, "get_provider", lambda _mode: provider)
    async with api_client as api:
        created = await api.post("/api/runs", json={"mode": "api", "posts_per_run": len(cases)})
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        detail = (await api.get(path)).json()
        assert detail["status"] == "completed"
        warnings = detail["warnings"]
        assert any("retrieved 1 of 3" in warning for warning in warnings)
        assert any("reported 1" in warning for warning in warnings)
        assert sum("completeness unverified" in warning for warning in warnings) == 2
        posts = (await api.get(f"{path}/posts")).json()
        assert {
            post["url"].rsplit("/", 1)[-1]: (
                post["comments_retrieved"],
                post["comment_count_reported"],
                post["comment_completeness"],
            )
            for post in posts
        } == cases
        people = (await api.get(f"{path}/commenters")).json()
        assert [person["rank"] for person in people] == [1, 2, 3, 4]
        assert all(
            person["profile_url"] is None and person["profile_link_missing"] for person in people
        )
        exported = (await api.get(f"{path}/export.json")).json()
        assert exported["run"]["data_source_label"] == "Licensed provider data"
        assert {post["id"]: post["comment_completeness"] for post in posts} == {
            post["id"]: post["comment_completeness"] for post in exported["posts"]
        }
        assert all(person["profile_link_missing"] for person in exported["commenters"])
        rows = list(csv.DictReader((await api.get(f"{path}/export.csv")).text.splitlines()))
        assert {row["data_source_label"] for row in rows} == {"Licensed provider data"}
        linked = [row for row in rows if row["row_type"] == "comment_link"]
        assert len(linked) == 6 and all(row["profile_link_missing"] == "True" for row in linked)
        post_only = [row for row in rows if row["row_type"] == "post"]
        assert {row["post_url"].rsplit("/", 1)[-1] for row in post_only} == {"unknown", "zero"}
        assert all(not row["link_id"] and not row["rank"] for row in post_only)
        assert len(rows) == len(linked) + len(post_only)
        assert all(
            row["comment_completeness"] == cases[row["post_url"].rsplit("/", 1)[-1]][2]
            for row in rows
        )
        assert any(
            "reported comment count unknown" in message
            for message in json.loads(rows[0]["run_warnings"])
        )


@pytest.mark.parametrize("analysis_mode", ["auto", "local_only"])
@pytest.mark.anyio
async def test_dashboard_discovery_without_model_keys(
    monkeypatch: pytest.MonkeyPatch, analysis_mode: str, api_client: httpx.AsyncClient
) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("ANALYSIS_MODE", analysis_mode)
    monkeypatch.setenv("EXPLAIN_WITH_LLM", "true")
    for prefix in ("LLM", "LLM_FALLBACK", "EMBEDDING"):
        for suffix in ("BASE_URL", "API_KEY", "MODEL"):
            monkeypatch.delenv(f"{prefix}_{suffix}", raising=False)
    monkeypatch.setattr(orchestrator, "model_client", LlmClient)
    get_settings.cache_clear()

    async with api_client as api:
        created = await api.post("/api/discover", json={"mode": "test", "phrase": "K12 B2B Sales"})
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        run = (await api.get(path)).json()
        assert run["status"] == "completed" and run["stage"] == 5
        assert run["analysis_method"] == "rules+local" and run["analysis_quality"] == "reduced"
        assert any(
            "Analysis quality reduced: rules+local" in warning for warning in run["warnings"]
        )
        assert all("Set LLM_BASE_URL" not in warning for warning in run["warnings"])
        people = (await api.get(f"{path}/commenters")).json()
        assert people and all(p["analysis_method"] == "rules+local" for p in people)


@pytest.mark.parametrize("analysis_mode", ["auto", "local_only"])
@pytest.mark.anyio
async def test_offline_ranking_and_method_metadata(
    monkeypatch: pytest.MonkeyPatch, analysis_mode: str, api_client: httpx.AsyncClient
) -> None:
    # Auto has no credentials; local-only must ignore even fully configured services.
    model_url = "https://model.example.invalid/v1" if analysis_mode == "local_only" else ""
    settings = Settings(
        _env_file=None,
        analysis_mode=analysis_mode,
        explain_with_llm=True,
        llm_base_url=model_url,
        llm_model="mock",
        llm_api_key="fixture" if model_url else "",
        llm_fallback_base_url="",
        llm_fallback_model="",
        llm_fallback_api_key="",
        embedding_base_url=model_url,
        embedding_model="mock",
        embedding_api_key="fixture" if model_url else "",
    )
    observed_clients = []

    def reject_request(_request: httpx.Request) -> httpx.Response:
        pytest.fail("An offline run attempted a model request")

    def offline_client(session: Session, run_id: str) -> LlmClient:
        client = LlmClient(
            session, run_id, settings=settings, transport=httpx.MockTransport(reject_request)
        )
        observed_clients.append(client)
        return client

    monkeypatch.setattr(orchestrator, "model_client", offline_client)
    data = supplied_data()
    post_url = data["posts"][0]["url"]
    data["comments"] = [
        {
            "post_url": post_url,
            "commenter_name": name,
            "headline": headline,
            "comment_text": "Thanks for sharing.",
        }
        for name, headline in (
            ("Synthetic Advisor", "I help founding teams of campuses improve enrollment"),
            ("Synthetic Vendor", "Office furniture vendor | school school K12 K12 sales"),
        )
    ]
    async with api_client as api:
        created = await api.post("/api/runs", json={"mode": "supplied", "supplied_data": data})
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        run = (await api.get(path)).json()
        assert run["status"] == "completed" and run["stage"] == 5
        assert run["analysis_method"] == "rules+local" and run["analysis_quality"] == "reduced"
        assert any("Analysis quality reduced: rules+local (2)" in w for w in run["warnings"])
        advisor, vendor = (await api.get(f"{path}/commenters")).json()
        assert (
            advisor["persona_label"] == "consultant_advisor" and vendor["persona_label"] == "other"
        )
        assert advisor["rank"] == 1 and vendor["rank"] == 2
        assert advisor["evidence_level"] == "supported"
        assert vendor["evidence_level"] == "clear_non_match"
        assert advisor["engagement_depth"] == vendor["engagement_depth"] == 0
        assert advisor["organization"] is None and advisor["location"] is None
        assert all(
            p["analysis_method"] == "rules+local" and p["provisional"] for p in (advisor, vendor)
        )
        assert all(p["needs_review"] == (analysis_mode == "auto") for p in (advisor, vendor))
        exported = (await api.get(f"{path}/export.json")).json()
        assert exported["run"]["warnings"] == run["warnings"]
        assert exported["run"]["analysis_method"] == "rules+local"
        assert {p["analysis_method"] for p in exported["commenters"]} == {"rules+local"}
        assert {p["analysis_method"] for p in exported["posts"][0]["commenters"]} == {"rules+local"}
        rows = list(csv.DictReader((await api.get(f"{path}/export.csv")).text.splitlines()))
        assert len(rows) == 2
        for row in rows:
            assert row["analysis_method"] == row["run_analysis_method"] == "rules+local"
            assert row["analysis_quality"] == "reduced"
            assert json.loads(row["run_warnings"]) == run["warnings"]
    assert len(observed_clients) == 1 and observed_clients[0].call_count == 0


@pytest.mark.parametrize(
    ("phrase", "message"),
    [
        ("", "Search phrase must not be empty."),
        (" \t\n\u0085", "Search phrase must not be empty."),
        (" ab ", "Search phrase must have 3-120 characters."),
        ("x" * 121, "Search phrase must have 3-120 characters."),
        ("!?...", "Search phrase must contain at least two letters or digits."),
        ("🌟🎓❤️", "Search phrase must contain at least two letters or digits."),
        ("1️⃣2️⃣", "Search phrase must contain at least two letters or digits."),
        ("K?!", "Search phrase must contain at least two letters or digits."),
    ],
)
@pytest.mark.anyio
async def test_cli_and_api_reject_invalid_phrases(
    db: Session, phrase: str, message: str, api_client: httpx.AsyncClient
) -> None:
    result = CliRunner().invoke(
        cli_app, ["run", "--mode", "test", "--phrase", phrase], env={"COLUMNS": "120"}
    )
    assert result.exit_code == 2 and message in result.output
    async with api_client as client:
        for path in ("/api/discover", "/api/runs"):
            response = await client.post(path, json={"mode": "test", "phrase": phrase})
            assert response.status_code == 422 and response.json() == {"detail": message}
    assert db.scalar(select(Run.id)) is None


@pytest.mark.anyio
async def test_api_phrase_error_omits_contact_input(api_client: httpx.AsyncClient) -> None:
    async with api_client as client:
        response = await client.post(
            "/api/discover", json={"mode": "test", "phrase": "fixture@example.invalid"}
        )
    assert response.status_code == 422
    assert response.json() == {"detail": "Search phrase must not include contact information."}


@pytest.mark.parametrize("with_marker", [True, False])
@pytest.mark.anyio
async def test_saved_no_match_uses_current_message_at_read_time(
    db: Session, with_marker: bool, api_client: httpx.AsyncClient
) -> None:
    legacy_message = "No posts in this dataset match; use supplied or API mode."
    run_id = create_run(db, "cricket coaching", "test")
    run = db.get(Run, run_id)
    assert run is not None
    run.status = "completed"
    run.stage = 3 if with_marker else 5
    empty_warning = f"Requested {run.config_json['posts_per_run']} posts; only 0 are available."
    run.warnings_json = [empty_warning]
    if with_marker:
        run.config_json = {**run.config_json, "no_match_message": legacy_message}
        run.warnings_json = [empty_warning, legacy_message]
    db.commit()

    async with api_client as client:
        path = f"/api/runs/{run_id}"
        detail = (await client.get(path)).json()
        assert (await client.get("/api/runs")).json() == [detail]
        for format_ in ("csv", "json"):
            export = await client.get(f"{path}/export.{format_}")
            assert export.status_code == 409 and export.json() == {"detail": NO_MATCH}
    assert detail["no_match_message"] == detail["config"]["no_match_message"] == NO_MATCH
    assert detail["warnings"] == [empty_warning, NO_MATCH]
    db.refresh(run)
    assert run.config_json.get("no_match_message") == (legacy_message if with_marker else None)


@pytest.mark.anyio
async def test_upload_to_waiting_run_with_previously_valid_phrase(
    db: Session, api_client: httpx.AsyncClient
) -> None:
    run = Run(phrase="!!!", mode="supplied", data_source="SUPPLIED", status="awaiting_data")
    db.add(run)
    db.commit()

    async with api_client as client:
        path = f"/api/runs/{run.id}"
        assert (await client.post(f"{path}/supplied", json=supplied_data())).status_code == 202
        detail = (await client.get(path)).json()
        assert detail["status"] == "completed" and detail["phrase"] == "!!!"
        assert detail["no_match_message"] == NO_MATCH
        assert [post["phrase_match"] for post in (await client.get(f"{path}/posts")).json()] == [
            "none"
        ]


@pytest.mark.anyio
async def test_workbench_discovery_and_export_with_configured_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api_client: httpx.AsyncClient
) -> None:
    source = tmp_path / "curated.json"
    dataset = supplied_data()
    dataset["phrase"] = "K12 B2B Sales"
    dataset["posts"][0]["author_headline"] = "School Director contact@example.invalid"
    expected_matches = {dataset["posts"][0]["url"]: "exact"}
    for index, (snippet, label) in enumerate(
        [
            ("Fixture about #K12Sales and B2B", "tokens_all"),
            ("Fixture about K12", "tokens_partial"),
            ("Unrelated fixture", "none"),
        ],
        start=2,
    ):
        url = f"https://example.invalid/post/{index}"
        dataset["posts"].append({"url": url, "author_name": "Fixture", "snippet": snippet})
        dataset["comments"].append({**dataset["comments"][0], "post_url": url})
        expected_matches[url] = label
    source.write_text(json.dumps(dataset), encoding="utf-8")
    monkeypatch.setenv("SUPPLIED_FILE_PATH", str(source))
    get_settings.cache_clear()
    async with api_client as client:
        request = {"mode": "supplied", "use_configured_supplied_file": True}
        invalid = await client.post("/api/discover", json={**request, "mode": "test"})
        assert invalid.status_code == 422
        created = await client.post("/api/discover", json=request)
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        detail = (await client.get(path)).json()
        assert detail["status"] == "completed"
        assert detail["config"]["supplied_input"] == "configured_file"
        assert any("phrase_match=tokens_partial" in warning for warning in detail["warnings"])
        assert any("phrase_match=none" in warning for warning in detail["warnings"])
        posts = {row["url"]: row for row in (await client.get(f"{path}/posts")).json()}
        assert posts[dataset["posts"][0]["url"]]["author_headline"] == "School Director"
        assert {url: row["phrase_match"] for url, row in posts.items()} == expected_matches
        for output in ("csv", "json"):
            download = await client.get(f"{path}/export", params={"format": output})
            legacy = await client.get(f"{path}/export.{output}")
            assert download.status_code == 200
            assert download.headers["Content-Disposition"] == legacy.headers["Content-Disposition"]
            assert download.content == legacy.content
            if output == "csv":
                matches = {
                    row["post_url"]: row["phrase_match"]
                    for row in csv.DictReader(download.text.splitlines())
                }
            else:
                matches = {row["url"]: row["phrase_match"] for row in download.json()["posts"]}
            assert matches == expected_matches


def test_supplied_adapter_rejects_explicit_test_provenance() -> None:
    from app.providers.base import ProviderDataError
    from app.providers.supplied_provider import SuppliedProvider

    for mark in ("dataset", "post", "comment"):
        source = {"phrase": "K12 B2B Sales", **supplied_data()}
        record = source if mark == "dataset" else source[f"{mark}s"][0]
        record["data_source"] = "LABELED_TEST_DATASET"
        with pytest.raises(ProviderDataError, match="Labeled synthetic data must use test mode"):
            SuppliedProvider(source).discover_posts("K12 B2B Sales")


@pytest.mark.parametrize(
    ("phrase", "mode", "labels", "message"),
    [
        ("school leadership", "test", [], NO_MATCH),
        ("cricket coaching", "test", [], NO_MATCH),
        ("school leadership", "supplied", ["exact"], None),
        ("cricket coaching", "supplied", ["none"], NO_MATCH),
        ("cricket coaching", "api", ["none"], NO_MATCH),
    ],
)
@pytest.mark.anyio
async def test_cli_and_api_alternate_phrases(
    db: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phrase: str,
    mode: str,
    labels: list[str],
    message: str | None,
    api_client: httpx.AsyncClient,
) -> None:
    dataset = supplied_data()
    dataset["phrase"] = "school leadership"
    dataset["posts"][0]["snippet"] = "A fixture about school leadership."
    output = tmp_path / "results"
    args = ["run", "--phrase", phrase, "--mode", mode, "--export-dir", str(output)]
    request = {"phrase": phrase, "mode": mode}
    if mode == "supplied":
        source = tmp_path / "supplied-fixture.json"
        source.write_text(json.dumps(dataset), encoding="utf-8")
        args.extend(["--supplied-file", str(source)])
        request = {**request, "supplied_data": dataset}
    elif mode == "api":

        def vendor(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/posts/search":
                return httpx.Response(200, json={"posts": dataset["posts"]})
            assert request.url.path == "/comments"
            return httpx.Response(200, json={"comments": dataset["comments"]})

        provider = ApiProvider(
            Settings(
                _env_file=None,
                data_provider_base_url="https://vendor.example.invalid",
                data_provider_api_key="fixture-key",
            ),
            transport=httpx.MockTransport(vendor),
        )
        monkeypatch.setattr(cli, "get_provider", lambda mode: provider)
        monkeypatch.setattr(run_routes, "get_provider", lambda mode: provider)
    if message:

        def unexpected_model(*args: object) -> None:
            pytest.fail("No-match runs must not construct a model client.")

        monkeypatch.setattr(orchestrator, "model_client", unexpected_model)

    result = CliRunner().invoke(cli_app, args)
    assert result.exit_code == 0, result.output
    cli_run = db.scalars(select(Run)).one()
    assert cli_run.status == "completed"
    assert cli_run.config_json.get("no_match_message") == message
    if message:
        assert message in result.output
        assert "Model calls: 0" in result.output and "No ranked exports written." in result.output
        assert not output.exists()
        assert db.scalar(select(func.count()).select_from(PostCommentLink)) == len(labels)
    else:
        assert {path.suffix for path in output.iterdir()} == {".csv", ".json"}

    async with api_client as client:
        created = await client.post("/api/runs", json=request)
        assert created.status_code == 202
        path = f"/api/runs/{created.json()['run_id']}"
        detail = (await client.get(path)).json()
        assert detail["status"] == "completed" and detail["no_match_message"] == message
        expected_stages = ["completed"] * 3 + ["skipped" if message else "completed"] * 2
        assert list(detail["stage_statuses"].values()) == expected_stages
        posts = (await client.get(f"{path}/posts")).json()
        assert [post["phrase_match"] for post in posts] == labels
        ranked = (await client.get(f"{path}/commenters")).json()
        if message:
            assert message in detail["warnings"]
            assert detail["config"]["extracted_commenters"] == len(labels)
            assert ranked == []
        else:
            assert len(ranked) == 1 and ranked[0]["posts"][0]["url"] == posts[0]["url"]
        for format_ in ("json", "csv"):
            export = await client.get(f"{path}/export", params={"format": format_})
            assert export.status_code == (409 if message else 200)
            if message:
                assert export.json() == {"detail": message}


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


@pytest.mark.parametrize("input_method", ["explicit_file", "configured_file"])
def test_cli_supplied_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, input_method: str
) -> None:
    supplied = tmp_path / "fixture.json"
    supplied.write_text(
        json.dumps({"phrase": "K12 B2B Sales", **supplied_data()}), encoding="utf-8"
    )
    out = tmp_path / "synthetic-exports"
    args = ["run", "--mode", "supplied", "--export-dir", str(out)]
    if input_method == "explicit_file":
        args.extend(["--supplied-file", str(supplied)])
    else:
        monkeypatch.setenv("SUPPLIED_FILE_PATH", str(supplied))
        get_settings.cache_clear()

    run = CliRunner().invoke(cli_app, args)
    assert run.exit_code == 0, run.output
    assert "DATA_SOURCE: SUPPLIED" in run.output and "User-supplied export" in run.output
    payload = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    assert payload["run"]["data_source"] == "SUPPLIED"
    assert payload["run"]["data_source_label"] == "User-supplied export"
    assert payload["run"]["config"]["supplied_input"] == input_method
    with next(out.glob("*.csv")).open(encoding="utf-8", newline="") as stream:
        assert {
            (row["data_source"], row["data_source_label"]) for row in csv.DictReader(stream)
        } == {("SUPPLIED", "User-supplied export")}


def test_cli_runs_and_audits_then_purges(db: Session) -> None:
    runner = CliRunner()
    started = monotonic()
    run = runner.invoke(cli_app, ["run", "--mode", "test", "--top", "5"])
    assert run.exit_code == 0, run.output
    assert monotonic() - started < 120
    assert "LABELED_TEST_DATASET" in run.output and "Posts: 5" in run.output
    assert "Labeled test dataset (synthetic, not real LinkedIn data)" in run.output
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
    tables = (Run, Post, Commenter, PostCommentLink, LlmCacheEntry)
    for table in tables:
        assert db.scalar(select(func.count()).select_from(table)) > 0
    deleted = runner.invoke(cli_app, ["purge", "--run-id", run_id])
    assert deleted.exit_code == 0 and "Deleted runs: 1" in deleted.output
    for table in tables:
        assert db.scalar(select(func.count()).select_from(table)) == 0


@pytest.mark.anyio
async def test_audit_and_age_purge(
    db: Session, tmp_path: Path, api_client: httpx.AsyncClient
) -> None:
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
    async with api_client as client:
        assert (await client.post("/api/purge", json={"older_than_days": 7})).json() == {
            "deleted": 1
        }

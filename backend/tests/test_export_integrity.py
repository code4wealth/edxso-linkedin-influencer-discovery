import csv
import json
from io import StringIO
from pathlib import Path
from urllib.parse import unquote

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app.audit import database_has_contacts
from app.config import Settings
from app.db.models import Commenter, Post, PostCommentLink
from app.llm.client import LlmClient
from app.pipeline.export import csv_cell, load_snapshot
from app.pipeline.orchestrator import run_pipeline
from app.providers.base import contains_contacts
from cli import app

FIELDS = set(
    (
        "run_id phrase data_source rank total_score persona_fit "
        "multi_school_reach engagement_depth "
        "commenter_name profile_url headline role organization location persona_label explanation "
        "post_url post_author post_date post_snippet comment_excerpt commented_at "
        "school_ecosystem_signals all_post_urls analysis_quality analysis_status"
    ).split()
)
TEXT_FIELDS = (
    "phrase commenter_name headline role organization location explanation "
    "post_author post_snippet comment_excerpt"
).split()
POINTS = ("persona_fit", "multi_school_reach", "engagement_depth")


def _verify(session: Session, run_id: str, folder: Path, method: str, *, bom: bool) -> None:
    snapshot = load_snapshot(session, run_id)
    csv_body = (folder / snapshot.filename("csv")).read_bytes()
    json_body = (folder / snapshot.filename("json")).read_bytes()
    assert csv_body == snapshot.encode("csv", csv_bom=bom)
    assert json_body == snapshot.encode("json")
    rows = list(csv.DictReader(StringIO(csv_body.decode("utf-8-sig"), newline="")))
    payload = json.loads(json_body)
    assert FIELDS <= rows[0].keys()
    assert payload["run"]["data_source"] == "LABELED_TEST_DATASET"
    assert {r["data_source"] for r in rows} == {"LABELED_TEST_DATASET"}
    assert {r["run_id"] for r in rows} == {run_id}
    assert {r["generated_at"] for r in rows} == {payload["run"]["generated_at"]}
    assert not database_has_contacts(session, run_id)
    assert session.execute(text("PRAGMA foreign_key_check")).first() is None

    people = list(session.scalars(select(Commenter).where(Commenter.run_id == run_id)))
    posts = list(session.scalars(select(Post).where(Post.run_id == run_id)))
    links = list(session.scalars(select(PostCommentLink).where(PostCommentLink.run_id == run_id)))
    exported = payload["commenters"]
    expected_quality = "full" if method == "llm+embedding" else "reduced"
    expected_status = "classified" if method == "llm+embedding" else "rule_based"
    assert payload["run"]["analysis_method"] == method
    assert payload["run"]["analysis_quality"] == expected_quality
    assert {r["analysis_quality"] for r in rows} == {expected_quality}
    assert len(people) == len(exported) == len({r["commenter_id"] for r in rows}) == 50
    assert (
        {p.id for p in people} == {p["id"] for p in exported} == {r["commenter_id"] for r in rows}
    )
    assert len(posts) == len(payload["posts"]) == 5
    assert (
        {p.id for p in posts} == {p["id"] for p in payload["posts"]} == {r["post_id"] for r in rows}
    )
    assert len(rows) == len(links) == 76
    assert {link.commenter_id for link in links} == {p.id for p in people}
    assert {r["link_id"] for r in rows} == {link.id for link in links}
    for nested in (
        [link for p in exported for post in p["posts"] for link in post["comments"]],
        [link for post in payload["posts"] for p in post["commenters"] for link in p["comments"]],
    ):
        assert len(nested) == 76
        assert {item["link_id"] for item in nested} == {link.id for link in links}

    triple = [p for p in exported if p["display_name"] == "Test Persona 001"]
    assert len(triple) == 1 and len(triple[0]["posts"]) == 3
    assert sum(row["commenter_id"] == triple[0]["id"] for row in rows) == 3
    ranks = [p["rank"] for p in exported]
    totals = [p["total_score"] for p in exported]
    assert ranks == list(range(1, 51)) and totals == sorted(totals, reverse=True)
    assert [int(r["rank"]) for r in rows] == sorted(int(r["rank"]) for r in rows)
    assert [float(r["total_score"]) for r in rows] == sorted(
        (float(r["total_score"]) for r in rows), reverse=True
    )
    by_person = {p["id"]: p for p in exported}
    for p in exported:
        assert abs(sum(p["score_breakdown"][key] for key in POINTS) - p["total_score"]) <= 0.01
        assert p["profile_url"] and p["explanation"]
        assert p["analysis_method"] == method and p["analysis_status"] == expected_status
        assert not p["needs_review"]
        if method == "llm+embedding":
            assert p["location"]
    for row in rows:
        person = by_person[row["commenter_id"]]
        assert row["analysis_status"] == person["analysis_status"]
        assert set(json.loads(row["all_post_urls"])) == {p["url"] for p in person["posts"]}
        assert not any(contains_contacts(row[key]) for key in TEXT_FIELDS)
        assert not any(
            contains_contacts(unquote(row[key]), identifier=True)
            for key in ("post_url", "profile_url")
        )
        assert json.loads(row["school_ecosystem_signals"]) == person["school_ecosystem_signals"]


@pytest.mark.usefixtures("fake_services")
@pytest.mark.parametrize("method", ["llm+embedding", "rules+local"])
def test_exported_files_reconcile_with_db(db: Session, tmp_path: Path, method: str) -> None:
    def local_client(session: Session, run_id: str) -> LlmClient:
        return LlmClient(
            session, run_id, settings=Settings(_env_file=None, analysis_mode="local_only")
        )

    result = run_pipeline(db, client_factory=local_client if method == "rules+local" else None)
    if method == "rules+local":
        assert result.model_calls == 0
    run_id = result.ingestion.run_id
    for dirname, flags in [("plain", []), ("bom", ["--csv-bom"])]:
        folder = tmp_path / dirname
        args = ["export", "--run-id", run_id, "--out", str(folder), *flags]
        assert CliRunner().invoke(app, args).exit_code == 0
        assert CliRunner().invoke(app, args).exit_code == 0
        _verify(db, run_id, folder, method, bom=bool(flags))
    assert (tmp_path / "bom" / f"run-{run_id}.csv").read_bytes().startswith(b"\xef\xbb\xbf")


@pytest.mark.usefixtures("fake_services")
def test_multiline_csv_and_formula_protection(db: Session) -> None:
    run_id = run_pipeline(db).ingestion.run_id
    link = db.scalars(select(PostCommentLink).limit(1)).one()
    link.comment_excerpt = '= "Quoted, value"\nSecond line — café'
    db.commit()
    snapshot = load_snapshot(db, run_id)
    rows = list(csv.DictReader(StringIO(snapshot.render("csv"), newline="")))
    assert next(row for row in rows if row["link_id"] == link.id)["comment_excerpt"] == csv_cell(
        link.comment_excerpt
    )
    assert b'""Quoted, value""\nSecond line' in snapshot.encode("csv")

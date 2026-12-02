import csv
import json
from io import StringIO
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app.config import PROJECT_ROOT
from app.db.models import Commenter, Post, PostCommentLink
from app.pipeline.export import ExportError, csv_cell, load_snapshot
from app.pipeline.orchestrator import create_run, run_pipeline
from app.providers.base import contains_contacts
from app.providers.test_provider import TestProvider
from cli import app as cli_app

pytestmark = pytest.mark.usefixtures("fake_services")
DATASET = PROJECT_ROOT / "backend/data/test_dataset/dataset.json"


@pytest.mark.anyio
async def test_exports_preserve_snapshot_and_traceability(
    db: Session, tmp_path: Path, api_client: httpx.AsyncClient
) -> None:
    run = run_pipeline(db, provider=TestProvider(DATASET), posts_per_run=5).ingestion
    snapshot = load_snapshot(db, run.run_id)
    csv_text, json_text = snapshot.render("csv"), snapshot.render("json")
    assert csv_text == load_snapshot(db, run.run_id).render("csv")
    assert json_text == load_snapshot(db, run.run_id).render("json")
    rows = list(csv.DictReader(StringIO(csv_text)))
    data = json.loads(json_text)
    text_fields = (
        "name",
        "headline",
        "role",
        "org",
        "location",
        "explanation",
        "comment_excerpt",
        "post_author",
        "post_snippet",
        "phrase",
    )
    # Check typed text fields, not UUIDs or timestamps that can resemble phone numbers.
    assert not any(contains_contacts(row[key]) for row in rows for key in text_fields)
    assert not contains_contacts(
        json.dumps(
            [
                [
                    p[key]
                    for key in (
                        "display_name",
                        "headline",
                        "role",
                        "organization",
                        "location",
                        "explanation",
                        "evidence",
                        "signals",
                    )
                ]
                for p in data["commenters"]
            ]
        )
    )
    assert data["run"]["generated_at"] == data["run"]["finished_at"]
    assert data["run"]["data_source"] == "LABELED_TEST_DATASET"
    assert {row["data_source"] for row in rows} == {"LABELED_TEST_DATASET"}
    assert {row["generated_at"] for row in rows} == {data["run"]["generated_at"]}
    post_ids = set(db.scalars(select(Post.id).where(Post.run_id == run.run_id)))
    people_ids = set(db.scalars(select(Commenter.id).where(Commenter.run_id == run.run_id)))
    assert {item["id"] for item in data["posts"]} == post_ids == {r["post_id"] for r in rows}
    assert (
        {item["id"] for item in data["commenters"]}
        == people_ids
        == {r["commenter_id"] for r in rows}
    )

    links = {
        item.id: (item.commenter_id, item.post_id, item.comment_excerpt)
        for item in db.scalars(select(PostCommentLink).where(PostCommentLink.run_id == run.run_id))
    }
    by_person = [
        link for p in data["commenters"] for post in p["posts"] for link in post["comments"]
    ]
    by_post = [
        link for p in data["posts"] for person in p["commenters"] for link in person["comments"]
    ]
    for exported in (rows, by_person, by_post):
        assert len(exported) == len(links) == run.counts.links
        assert {
            r["link_id"]: (r["commenter_id"], r["post_id"], r["comment_excerpt"]) for r in exported
        } == links
    fixture = json.loads(DATASET.read_text(encoding="utf-8"))
    name = next(
        c["commenter_name"] for c in fixture["comments"] if "three_posts" in c.get("_test_case", [])
    )
    matches = [p for p in data["commenters"] if p["display_name"] == name]
    assert len(matches) == 1 and len(matches[0]["posts"]) == 3
    assert sum(row["commenter_id"] == matches[0]["id"] for row in rows) == 3
    assert {row["comment_count_reported"] for row in rows if row["comments_retrieved"] == "16"} == {
        "18"
    }
    for person in data["commenters"]:
        scores = person["scores"]
        parts = scores["persona_fit"] + scores["multi_school_reach"] + scores["engagement_depth"]
        assert round(parts, 2) == scores["total_score"]

    runner = CliRunner()
    result = runner.invoke(
        cli_app, ["export", "--run-id", run.run_id, "--format", "both", "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    async with api_client as client:
        for kind, expected in (("csv", csv_text), ("json", json_text)):
            filename = snapshot.filename(kind)
            response = await client.get(f"/api/runs/{run.run_id}/export.{kind}")
            assert (
                response.status_code == 200 and filename in response.headers["Content-Disposition"]
            )
            assert (
                response.content == (tmp_path / filename).read_bytes() == expected.encode("utf-8")
            )
        assert (await client.get("/api/runs/missing/export.json")).status_code == 404
        pending = create_run(db, "K12 B2B Sales", "supplied", awaiting_data=True)
        assert (await client.get(f"/api/runs/{pending}/export.csv")).status_code == 409


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", " \t="])
def test_csv_formula_prefixes(prefix: str) -> None:
    assert csv_cell(f"{prefix}FORMULA()") == f"'{prefix}FORMULA()"


def test_csv_round_trip_keeps_multiple_comments_and_safe_quoting(
    db: Session, tmp_path: Path
) -> None:
    url = "https://example.invalid/post/one"
    name = '=FORMULA("one,two")'
    data = {
        "phrase": "K12 B2B Sales",
        "posts": [{"url": url, "author_name": "Fixture", "snippet": "K12 B2B Sales"}],
        "comments": [
            {"post_url": url, "commenter_name": name, "comment_text": '@Say "one,two"'},
            {"post_url": url, "commenter_name": name, "comment_text": "Only this text, please"},
        ],
    }
    supplied = tmp_path / "supplied.json"
    supplied.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "exports"
    result = CliRunner().invoke(
        cli_app,
        ["run", "--mode", "supplied", "--supplied-file", str(supplied), "--export-dir", str(out)],
    )
    assert result.exit_code == 0, result.output
    with next(out.glob("*.csv")).open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 2 and {r["name"] for r in rows} == {"'" + name}
    assert {r["comment_excerpt"] for r in rows} == {'\'@Say "one,two"', "Only this text, please"}
    person = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))["commenters"][0]
    assert person["display_name"] == name
    assert len(person["posts"]) == 1 and len(person["posts"][0]["comments"]) == 2

    db.scalars(select(Commenter)).one().headline = "Contact fake@example.invalid"
    db.commit()
    with pytest.raises(ExportError, match="contact details detected"):
        load_snapshot(db, rows[0]["run_id"])

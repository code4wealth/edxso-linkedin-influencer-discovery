import json
from collections import Counter
from urllib.parse import urlsplit

import pytest
from typer.testing import CliRunner

from app.config import PROJECT_ROOT, get_settings
from app.db.models import LABELED_TEST_DATASET
from app.pipeline.runner import DEFAULT_PHRASE
from app.providers.registry import get_provider
from cli import app

EXTENDED_DATASET = PROJECT_ROOT / "backend/data/test_dataset_extended/dataset.json"
# Expected verbatim role, organisation, and location, in that order.
EXPECTED_HEADLINE_FIELDS = {
    101: ("Head of Operations", "Example Bramblewick Academy Trust", "Leeds"),
    102: ("Founder", "Sample Chalkorbit EdTech Ltd", "Pune"),
    103: ("School Director", "Demo Wrenmere Learning Academy", "Glasgow"),
    104: ("Trustee", "Example Foxglade Schools Foundation", "Bristol"),
    105: ("Partnerships Manager", "Sample Bellweather Principals Forum", "Cardiff"),
    106: ("Former Principal", "Demo Kestrelgate Primary School", "Durham"),
    107: ("Network Operations Lead", "Example Northquill Schools Network", "Manchester"),
    108: ("Literacy Workshop Facilitator", None, "York"),
    109: ("Curriculum Coach", None, None),
    110: ("Payroll Specialist", "Sample Ternbolt Marine Works", "Liverpool"),
    111: ("School Finance Manager", "Example Willowfen Academy Trust", "Nottingham"),
    112: ("Admissions Lead", "Demo Pebblearch School", "Reading"),
    113: ("Co-founder", "Sample Deskfinch Learning Tools", "Bengaluru"),
    114: ("Warehouse Planner", "Example Cinderwing Logistics", "Coventry"),
    115: ("Product Illustrator", None, "Bath"),
    116: ("School Librarian", "Demo Fernbridge Academy", None),
    117: ("Cabinet Repair Technician", None, None),
    118: ("Compliance Analyst", "Sample Mothglass Insurance", None),
    119: ("Regional Academic Lead", "Example Alderloop Education Trust", "Sheffield"),
    120: ("Community Events Coordinator", "Demo Copperjay Arts Circle", "Dundee"),
}


@pytest.mark.usefixtures("fake_services")
def test_extended_dataset_is_labeled_and_selectable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATASET_PATH", str(EXTENDED_DATASET))
    get_settings.cache_clear()
    provider = get_provider("test")
    posts, discovery = provider.discover_posts(DEFAULT_PHRASE, limit=2)
    comments, extraction = provider.fetch_comments(posts)
    assert discovery.data_source == extraction.data_source == LABELED_TEST_DATASET
    assert not (discovery.warnings or extraction.warnings)
    assert len(posts) == 2 and len(comments) == 20
    assert Counter(comment.post_url for comment in comments) == {
        post.url: post.expected_comment_count for post in posts
    }

    raw = json.loads(EXTENDED_DATASET.read_text(encoding="utf-8"))
    assert raw["data_source"] == LABELED_TEST_DATASET
    assert all(row["data_source"] == LABELED_TEST_DATASET for row in raw["posts"] + raw["comments"])
    assert all(urlsplit(post.url).hostname == "example.invalid" for post in posts)
    assert len({comment.commenter_profile_url for comment in comments}) == 20
    assert {comment.commenter_name for comment in comments} == {
        f"Test Persona {number}" for number in EXPECTED_HEADLINE_FIELDS
    }
    for comment in comments:
        number = int(comment.commenter_name.rsplit(maxsplit=1)[-1])
        assert comment.commenter_profile_url == f"https://example.invalid/in/test-persona-{number}"
        assert comment.headline and all(
            value in comment.headline for value in EXPECTED_HEADLINE_FIELDS[number] if value
        )

    run = CliRunner().invoke(app, ["run", "--mode", "test", "--posts", "2", "--top", "1"])
    assert run.exit_code == 0
    assert "DATA_SOURCE: LABELED_TEST_DATASET" in run.output
    assert "Posts: 2  Commenters: 20  Links: 20  Review: 0" in run.output

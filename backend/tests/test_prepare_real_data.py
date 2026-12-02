import json
from pathlib import Path

import pytest

from app.providers.base import ProviderDataError
from scripts.prepare_real_data import prepare_dataset, prepare_file

pytestmark = pytest.mark.usefixtures("block_sockets")
LABEL = "LABELED_TEST_DATASET"
POST_URL = "https://example.invalid/TestPost"
PROFILE_URL = "https://www.linkedin.com/in/test-persona-fixture-001"


@pytest.fixture
def dataset() -> dict:
    return {
        "data_source": LABEL,
        "phrase": "K12 B2B Sales",
        "posts": [
            {
                "data_source": LABEL,
                "url": f"[{POST_URL}]({POST_URL})",
                "author_name": "Test Persona A",
                "posted_at": "2026-11-02",
                "snippet": "x" * 295 + " fixture@example.invalid " + "x" * 30,
            },
            {
                "data_source": LABEL,
                "url": "https://example.invalid/undated",
                "author_name": "Test Persona B",
                "posted_at": None,
                "snippet": "K12 B2B Sales",
            },
        ],
        "comments": [
            {
                "data_source": LABEL,
                "post_url": POST_URL,
                "commenter_name": "Test Persona C",
                "commenter_profile_url": (
                    "[Test Persona C](http://uk.linkedin.com/in/test-persona-fixture-001/?trk=1#top)"
                ),
                "headline": "Test role\n\nTest scope fixture@example.invalid",
                "comment_text": "Call +1 (202) 555-0100. " + "x" * 300,
                "commented_at": "2026-11-01",
            },
            {
                "data_source": LABEL,
                "post_url": POST_URL,
                "commenter_name": "Test Persona C",
                "commenter_profile_url": PROFILE_URL,
                "headline": None,
                "comment_text": "Test reply",
                "commented_at": "2026-11-02",
            },
            {
                "data_source": LABEL,
                "post_url": "https://example.invalid/undated",
                "commenter_name": "Test Persona D",
                "commenter_profile_url": None,
                "headline": None,
                "comment_text": "Test comment",
                "commented_at": None,
            },
        ],
    }


def test_prepares_file_without_changing_source(dataset: dict, tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    original = json.dumps(dataset).encode()
    source.write_bytes(original)
    output = tmp_path / "prepared.json"

    counts = prepare_file(source, output)

    assert source.read_bytes() == original
    prepared = json.loads(output.read_text(encoding="utf-8"))
    assert prepared["data_source"] == LABEL
    posts = prepared["posts"]
    comments = prepared["comments"]
    assert posts[0]["url"] == POST_URL
    assert posts[0]["snippet"] == "x" * 295 + " " + "x" * 4
    assert posts[1]["posted_at"] is None
    assert (
        comments[0]["commenter_profile_url"] == comments[1]["commenter_profile_url"] == PROFILE_URL
    )
    assert comments[0]["headline"] == "Test role Test scope"
    assert comments[0]["comment_text"] == "Call . " + "x" * 273
    assert comments[0]["commented_at"] is None
    assert comments[1]["commented_at"] == dataset["comments"][1]["commented_at"]
    assert comments[2]["commenter_profile_url"] is None
    assert counts == {
        "posts": 2,
        "comments": 3,
        "unique_commenters": 2,
        "missing_profile_urls": 1,
        "null_post_urls": 0,
        "null_post_dates": 1,
        "null_comment_post_urls": 0,
        "comments_before_post": 1,
        "emails_removed": 2,
        "phones_removed": 1,
    }


def test_prepares_comment_dates_by_instant_without_guessing_missing_dates() -> None:
    dates = ["2026-11-02T14:59:59+05:00", "2026-11-02T10:00:00Z", None]
    dataset = {
        "data_source": LABEL,
        "phrase": "K12 B2B Sales",
        "posts": [
            {
                "url": POST_URL,
                "author_name": "Test Persona A",
                "snippet": "K12 B2B Sales",
                "posted_at": "2026-11-02T10:00:00Z",
            }
        ],
        "comments": [
            {
                "post_url": POST_URL,
                "commenter_name": "Test Persona B",
                "comment_text": "Test reply",
                "commented_at": date,
            }
            for date in dates
        ],
    }
    prepared, counts = prepare_dataset(dataset)
    assert [row["commented_at"] for row in prepared["comments"]] == [None, dates[1], None]
    assert [row["commented_at"] for row in dataset["comments"]] == dates
    assert counts["comments_before_post"] == 1


@pytest.mark.parametrize(
    ("section", "field", "value", "message"),
    [
        ("posts", "url", None, "1 null post URLs"),
        ("comments", "post_url", None, "1 null comment post URLs"),
        ("comments", "post_url", "https://example.invalid/orphan", "no matching supplied post"),
        ("comments", "commenter_profile_url", "https://example.invalid/in/fixture", "profile URL"),
        ("posts", "posted_at", "invalid fixture date", "posted_at"),
    ],
)
def test_rejects_invalid_records_without_guessing(
    dataset: dict, section: str, field: str, value: str | None, message: str
) -> None:
    dataset[section][0][field] = value
    with pytest.raises(ProviderDataError, match=message):
        prepare_dataset(dataset)


def test_refuses_to_overwrite_source(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    with pytest.raises(ProviderDataError, match="different files"):
        prepare_file(source, source)

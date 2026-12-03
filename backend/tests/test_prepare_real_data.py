import json
import sys
from pathlib import Path

import pytest

from app.providers.base import ProviderDataError
from app.schemas.provider import PostRecord
from scripts.prepare_real_data import main, prepare_dataset, prepare_file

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
                "role": " Public role ",
                "organization": "Fixture Org fixture@example.invalid",
                "location": " ",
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
    assert (comments[0]["role"], comments[0]["organization"], comments[0]["location"]) == (
        "Public role",
        "Fixture Org",
        None,
    )
    assert all(comments[1][field] is None for field in ("role", "organization", "location"))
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
        "comment_dates_dropped": 0,
        "emails_removed": 3,
        "phones_removed": 1,
        "post_comment_counts": [
            {"post": 1, "retrieved": 2, "reported": None, "gap": None},
            {"post": 2, "retrieved": 1, "reported": None, "gap": None},
        ],
    }


def test_preparation_writes_explicit_totals_and_reports_gaps_in_file_order(dataset: dict) -> None:
    dataset["posts"][0]["expected_comment_count"] = 9
    prepared, counts = prepare_dataset(dataset, reported_totals=[5, 0])
    posts = prepared["posts"]
    assert [post["comment_count_reported"] for post in posts] == [5, 0]
    assert all("expected_comment_count" not in post for post in posts)
    assert [PostRecord.model_validate(post).expected_comment_count for post in posts] == [5, 0]
    assert counts["post_comment_counts"] == [
        {"post": 1, "retrieved": 2, "reported": 5, "gap": 3},
        {"post": 2, "retrieved": 1, "reported": 0, "gap": -1},
    ]
    assert dataset["posts"][0]["expected_comment_count"] == 9


@pytest.mark.parametrize("values", [[1], [0, -1], [0, True]])
def test_preparation_rejects_missing_or_invalid_totals(dataset: dict, values: list[int]) -> None:
    with pytest.raises(ProviderDataError, match="reported comment total|non-negative integers"):
        prepare_dataset(dataset, reported_totals=values)


def test_cli_prepares_selected_posts_with_keyed_totals_and_no_comment_dates(
    dataset: dict,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    second_url = dataset["posts"][1]["url"]
    dataset["posts"][0]["author_headline"] = "Test lead a@example.invalid +1 (202) 555-0101"
    dataset["comments"][0]["headline"] = "Test scope b@example.invalid +1 (202) 555-0102"
    dataset["comments"][1]["commented_at"] = "Unreliable date"
    dataset["comments"][0]["post_url"] = f"[Test Post]({POST_URL})"
    dataset["posts"].append({"url": None, "author_name": "Test Persona E"})
    dataset["comments"].append({"post_url": None, "commenter_name": "Test Persona E"})
    dataset["posts"].append({"url": "https://example.invalid/unselected"})
    dataset["comments"].append({"post_url": "https://example.invalid/unselected"})
    source = tmp_path / "source.json"
    selection = tmp_path / "selection.json"
    totals = tmp_path / "post_counts.json"
    output = tmp_path / "prepared.json"
    original = json.dumps(dataset).encode()
    source.write_bytes(original)
    selection.write_text(json.dumps([second_url, POST_URL]), encoding="utf-8")
    totals.write_text(json.dumps({POST_URL: 3, second_url: 1}), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "prepare_real_data",
            "--input",
            str(source),
            "--output",
            str(output),
            "--select",
            str(selection),
            "--drop-comment-dates",
            "--reported-totals-file",
            str(totals),
        ],
    )

    main()

    stdout, stderr = capsys.readouterr()
    counts = json.loads(stdout)
    prepared = json.loads(output.read_text(encoding="utf-8"))
    assert source.read_bytes() == original
    assert [row["url"] for row in prepared["posts"]] == [second_url, POST_URL]
    assert [row["posted_at"] for row in prepared["posts"]] == [None, "2026-11-02"]
    assert [row["post_url"] for row in prepared["comments"]] == [POST_URL, POST_URL, second_url]
    assert all(row["commented_at"] is None for row in prepared["comments"])
    assert prepared["posts"][1]["author_headline"] == "Test lead"
    assert prepared["comments"][0]["headline"] == "Test scope"
    assert counts["emails_removed"] == 4
    assert counts["phones_removed"] == 3
    assert counts["null_comment_post_urls"] == 0
    assert counts["comment_dates_dropped"] == 2
    assert counts["post_comment_counts"] == [
        {"post": 1, "retrieved": 1, "reported": 1, "gap": 0},
        {"post": 2, "retrieved": 2, "reported": 3, "gap": 1},
    ]
    assert "Comment count gaps on posts: 2." in stderr
    assert "LinkedIn may count replies differently from top-level comments." in stderr
    assert POST_URL not in stdout + stderr


@pytest.mark.parametrize(
    ("selection", "totals", "message"),
    [
        ([POST_URL, POST_URL], None, "distinct post URLs"),
        ([POST_URL, "https://example.invalid/missing"], None, "numbers missing from source: 2"),
        ([POST_URL], {"https://example.invalid/undated": 2}, "cover exactly"),
    ],
)
def test_preparation_rejects_inconsistent_selection(
    dataset: dict, selection: list[str], totals: dict[str, int] | None, message: str
) -> None:
    with pytest.raises(ProviderDataError, match=message):
        prepare_dataset(dataset, selected_urls=selection, reported_totals=totals)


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
        ("comments", "location", ["fixture"], "location"),
        ("posts", "posted_at", "invalid fixture date", "posted_at"),
    ],
)
def test_rejects_invalid_records_without_guessing(
    dataset: dict, section: str, field: str, value: object, message: str
) -> None:
    dataset[section][0][field] = value
    with pytest.raises(ProviderDataError, match=message):
        prepare_dataset(dataset)


def test_refuses_to_overwrite_source(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    with pytest.raises(ProviderDataError, match="different files"):
        prepare_file(source, source)

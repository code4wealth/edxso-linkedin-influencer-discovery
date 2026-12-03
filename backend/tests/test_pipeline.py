import json
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha1, sha256
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import database_has_contacts
from app.config import PROJECT_ROOT
from app.db.models import LABELED_TEST_DATASET, Commenter, Post, PostCommentLink, Run
from app.pipeline.dedupe import group_commenters, identity_for, normalize_url
from app.pipeline.runner import (
    DEFAULT_PHRASE,
    STAGES,
    RunCounts,
    normalize_phrase,
    run_stages_1_to_3,
)
from app.providers.base import DataProvider, ProviderDataError
from app.providers.test_provider import TestProvider
from app.schemas.provider import CommentRecord, PostRecord, ProviderResult

pytestmark = pytest.mark.usefixtures("block_sockets")
DATASET_PATH = PROJECT_ROOT / "backend/data/test_dataset/dataset.json"
POST_URL = "https://example.invalid/test/post/1"


def test_phrase_normalizes_whitespace() -> None:
    assert normalize_phrase(" \nK12\t B2B    Sales \t") == DEFAULT_PHRASE
    assert normalize_phrase(" x" + "x" * 119 + " ") == "x" * 120
    assert normalize_phrase("K12" + " " * 120 + "B2B Sales") == "K12 B2B Sales"
    assert normalize_phrase(" 🌟 É９ ") == "🌟 É９"


@pytest.mark.parametrize(
    ("phrase", "message"), [("", "empty"), (" \t\n", "empty"), ("ab", "3"), ("x" * 121, "120")]
)
def test_invalid_phrases_do_not_create_runs(db: Session, phrase: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        run_stages_1_to_3(db, phrase, TestProvider(DATASET_PATH))
    assert db.scalar(select(Run.id)) is None


def test_url_normalization() -> None:
    assert normalize_url(" HTTPS://www.EXAMPLE.invalid/Test/P001/?trk=fixture#comment ") == (
        "https://example.invalid/test/p001"
    )


def test_seeded_identity_cases_group_correctly() -> None:
    provider = TestProvider(DATASET_PATH)
    posts, _ = provider.discover_posts(DEFAULT_PHRASE)
    comments, _ = provider.fetch_comments(posts)
    groups = group_commenters(comments)

    variants = [group for group in groups.values() if group.display_name == "Test Persona 016"]
    assert len(variants) == 1
    assert len({row.commenter_profile_url for row in variants[0].comments}) == 2
    namesakes = [group for group in groups.values() if group.display_name == "Test Persona 014"]
    assert len(namesakes) == 2
    assert len({group.headline for group in namesakes}) == 2
    weak = [group for group in groups.values() if group.identity.weak]
    assert [group.display_name for group in weak] == ["Test Persona 017"]


def test_identity_priority_merges_only_unambiguous_provider_id_aliases() -> None:
    profile = "https://example.invalid/profile/p001"
    base = CommentRecord(
        post_url=POST_URL,
        commenter_name="Test Persona",
        headline="Test role",
        comment_text="Example",
    )
    by_url = base.model_copy(
        update={"commenter_profile_url": profile, "commenter_provider_id": profile}
    )
    by_id = base.model_copy(update={"commenter_provider_id": profile})
    fallback_variant = base.model_copy(
        update={"commenter_name": "test  persona", "headline": "TEST ROLE"}
    )
    groups = group_commenters([by_id, by_url, base, fallback_variant])
    assert len(groups) == 2
    assert groups[identity_for(by_url).key].comments == [by_id, by_url]
    assert groups[identity_for(base).key].comments == [base, fallback_variant]
    conflict = by_url.model_copy(update={"commenter_profile_url": f"{profile}/other"})
    assert len(group_commenters([by_id, by_url, conflict])) == 3
    assert identity_for(base).key == identity_for(fallback_variant).key
    assert not identity_for(by_id).weak
    assert (
        identity_for(base).key
        != identity_for(base.model_copy(update={"headline": "Other role"})).key
    )


class LocalProvider(DataProvider):
    name = "test"

    def __init__(self, posts: list[PostRecord], comments: list[CommentRecord]) -> None:
        self.posts = posts
        self.comments = comments
        self.requested: list[PostRecord] = []

    def is_configured(self) -> bool:
        return True

    def discover_posts(
        self, phrase: str, limit: int = 5
    ) -> tuple[list[PostRecord], ProviderResult]:
        assert limit == 5
        return self.posts, ProviderResult(
            data_source=LABELED_TEST_DATASET, warnings=["Fixture warning"]
        )

    def fetch_comments(
        self, posts: Sequence[PostRecord]
    ) -> tuple[list[CommentRecord], ProviderResult]:
        self.requested = list(posts)
        return self.comments, ProviderResult(data_source=LABELED_TEST_DATASET)


def test_discovery_dedupes_posts_and_extraction_keeps_each_comment(db: Session) -> None:
    post = PostRecord(url=POST_URL, author_name="Test Author", snippet=DEFAULT_PHRASE)
    newest = post.model_copy(
        update={
            "url": "https://www.EXAMPLE.invalid/Test/Post/1/?trk=test",
            "posted_at": datetime(2025, 1, 1, tzinfo=UTC),
            "expected_comment_count": 3,
        }
    )
    undated = post.model_copy(update={"url": "https://example.invalid/test/new"})
    unrelated = post.model_copy(
        update={"url": "https://example.invalid/test/unrelated", "phrase_match": "none"}
    )
    first = CommentRecord(
        post_url=POST_URL,
        commenter_name="Test First Name",
        commenter_provider_id="fixture:1",
        headline="First role",
        comment_text="Keep this excerpt.",
    )
    second = first.model_copy(
        update={
            "post_url": newest.url,
            "commenter_name": "Test Later Name",
            "headline": "Latest role",
            "comment_text": "Do not keep this excerpt.",
        }
    )
    third = second.model_copy(update={"headline": " "})
    provider = LocalProvider([post, undated, unrelated, newest], [first, second, third])
    result = run_stages_1_to_3(db, provider=provider)

    assert provider.requested == [newest, undated]
    assert result.counts == RunCounts(2, 3, 1, 3, 1, 0)
    assert set(result.warnings) == {
        "Fixture warning",
        "Requested 5 posts; only 2 are available.",
        f"{undated.url}: completeness unverified; reported comment count unknown (0 retrieved).",
    }
    commenter = db.scalars(select(Commenter)).one()
    assert (commenter.display_name, commenter.headline) == ("Test First Name", "Latest role")
    assert commenter.profile_url is None and not commenter.weak_identity
    assert Counter(db.scalars(select(PostCommentLink.comment_excerpt))) == {
        "Keep this excerpt.": 1,
        "Do not keep this excerpt.": 2,
    }
    row = db.scalars(select(Post).where(Post.url == POST_URL)).one()
    assert (row.comment_count_reported, row.comments_retrieved) == (3, 3)


def test_extraction_merges_provider_id_alias_across_posts(db: Session) -> None:
    post = PostRecord(url=POST_URL, author_name="Test Author", snippet=DEFAULT_PHRASE)
    second_post = post.model_copy(update={"url": f"{POST_URL}/second"})
    first = CommentRecord(
        post_url=post.url,
        commenter_name="Test Persona",
        commenter_provider_id="fixture-id",
        comment_text="First comment.",
    )
    profile = "https://example.invalid/profile/p001"
    second = first.model_copy(
        update={"post_url": second_post.url, "commenter_profile_url": profile}
    )
    provider = LocalProvider([post, second_post], [first, second])
    result = run_stages_1_to_3(db, provider=provider)
    assert result.counts == RunCounts(2, 2, 1, 2, 1, 0)
    person = db.scalars(select(Commenter)).one()
    links = db.scalars(select(PostCommentLink)).all()
    assert person.profile_url == profile and not person.weak_identity
    assert {link.commenter_id for link in links} == {person.id}
    assert len({link.post_id for link in links}) == 2
    run_stages_1_to_3(db, provider=provider, run_id=result.run_id)
    assert set(db.scalars(select(PostCommentLink.id))) == {link.id for link in links}


def test_pipeline_matches_independent_raw_fixture_counts(db: Session) -> None:
    raw = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    raw_counts: Counter[str] = Counter()
    person_counts: Counter[tuple[str, ...]] = Counter()
    pairs: set[tuple[tuple[str, ...], str]] = set()
    for comment in raw["comments"]:
        if url := comment["commenter_profile_url"]:
            # All fixture profiles share one host; their case-insensitive path identifies them.
            identity = ("profile", urlsplit(url).path.casefold().strip("/"))
        elif provider_id := comment["commenter_provider_id"]:
            identity = ("provider", provider_id)
        else:
            identity = ("weak", comment["commenter_name"], comment["headline"])
        person_counts[identity] += 1
        raw_counts[comment["post_url"]] += 1
        pairs.add((identity, comment["post_url"]))

    summary = run_stages_1_to_3(db, " K12  B2B\tSales ", TestProvider(DATASET_PATH))
    run = db.get(Run, summary.run_id)
    assert run.phrase == DEFAULT_PHRASE
    assert run.status == "completed" and run.stage_statuses == dict.fromkeys(STAGES, "completed")
    assert run.finished_at >= run.created_at
    assert run.data_source == raw["data_source"] == LABELED_TEST_DATASET
    assert run.warnings_json == summary.warnings

    posts = db.scalars(select(Post).where(Post.run_id == run.id)).all()
    people = db.scalars(select(Commenter).where(Commenter.run_id == run.id)).all()
    links = db.scalars(select(PostCommentLink).where(PostCommentLink.run_id == run.id)).all()
    expected = RunCounts(
        len(raw["posts"]),
        len(raw["comments"]),
        len(person_counts),
        len(pairs),
        sum(count > 1 for count in person_counts.values()),
        sum(identity[0] == "weak" for identity in person_counts),
    )
    assert summary.counts == expected
    assert len(posts) == expected.posts == 5
    assert len(people) == expected.commenters
    assert (
        len(links) == len({(link.commenter_id, link.post_id) for link in links}) == expected.links
    )
    assert sum(person.weak_identity for person in people) == expected.weak_identities
    assert all(person.is_test_record for person in people)
    assert all(len(link.comment_excerpt) <= 280 for link in links)
    stored_text = " ".join(
        [*(person.headline or "" for person in people), *(link.comment_excerpt for link in links)]
    )
    assert "test@example.invalid" not in stored_text and "555-0100" not in stored_text
    assert {link.commenter_id for link in links} == {person.id for person in people}
    assert {link.post_id for link in links} <= {post.id for post in posts}
    by_person = Counter(link.commenter_id for link in links)
    for tag, count in (("three_posts", 3), ("two_posts", 2)):
        name = next(
            row["commenter_name"] for row in raw["comments"] if tag in row.get("_test_case", [])
        )
        assert (
            by_person[next(person.id for person in people if person.display_name == name)] == count
        )

    assert all(post.comments_retrieved == raw_counts[post.url] for post in posts)
    variants = [post.provider_ref for post in posts if post.phrase_match == "variant"]
    assert variants == [
        post["provider_ref"] for post in raw["posts"] if DEFAULT_PHRASE not in post["snippet"]
    ]
    incomplete = [post for post in posts if post.comments_retrieved < post.comment_count_reported]
    assert len(incomplete) == 1
    assert [w for w in run.warnings_json if ": retrieved " in w] == [
        f"{incomplete[0].url}: retrieved 16 of 18 comments."
    ]


def test_standalone_ingestion_redacts_before_storage(db: Session) -> None:
    # A custom adapter can return records that bypass field validation.
    post = PostRecord(url=POST_URL, author_name="Test Author", snippet=DEFAULT_PHRASE).model_copy(
        update={
            "author_name": "Test Author contact@example.invalid",
            "author_headline": "Fixture Director (202) 555-0120",
            "snippet": f"{DEFAULT_PHRASE} 555-0100 update@example.invalid",
        }
    )
    comment = CommentRecord(
        post_url=POST_URL, commenter_name="Test Commenter", comment_text=""
    ).model_copy(
        update={
            "commenter_name": "Test Commenter contact@example.invalid",
            "headline": "Fixture Advisor +91 99999 01010",
            "comment_text": f"{'x' * 270} reply@example.invalid 555-0101 tail",
        }
    )

    result = run_stages_1_to_3(db, provider=LocalProvider([post], [comment]))

    assert not database_has_contacts(db, result.run_id)
    stored = db.scalars(select(Post)).one()
    person = db.scalars(select(Commenter)).one()
    link = db.scalars(select(PostCommentLink)).one()
    assert (stored.author_name, stored.author_headline, stored.snippet) == (
        "Test Author",
        "Fixture Director",
        DEFAULT_PHRASE,
    )
    assert (person.display_name, person.headline) == ("Test Commenter", "Fixture Advisor")
    assert link.comment_excerpt == "x" * 270 + " tail"
    assert (link.post_id, link.commenter_id) == (stored.id, person.id)


def _snapshot(db: Session) -> tuple[set[str], set[str], set[str]]:
    return (
        set(db.scalars(select(Post.id))),
        set(db.scalars(select(Commenter.id))),
        set(db.scalars(select(PostCommentLink.id))),
    )


def test_rerun_does_not_change_counts_or_ids(db: Session) -> None:
    provider = TestProvider(DATASET_PATH)
    first = run_stages_1_to_3(db, provider=provider)
    before = _snapshot(db)
    second = run_stages_1_to_3(db, provider=provider, run_id=first.run_id)
    assert second == first
    assert _snapshot(db) == before
    assert db.scalars(select(Run.id)).all() == [first.run_id]


def test_upgrade_legacy_identity_and_comment_hash_preserves_ids(db: Session) -> None:
    provider = TestProvider(DATASET_PATH)
    run_id = run_stages_1_to_3(db, provider=provider).run_id
    person = db.scalars(select(Commenter).where(Commenter.weak_identity)).one()
    posts, _ = provider.discover_posts(DEFAULT_PHRASE)
    comments, _ = provider.fetch_comments(posts)
    identity = identity_for(next(comment for comment in comments if comment.weak_identity))
    assert person.identity_key == identity.key and len(identity.key.rsplit(":", 1)[1]) == 40
    link = db.scalars(
        select(PostCommentLink).where(PostCommentLink.commenter_id == person.id)
    ).one()
    material = f"{link.post_id}\0{identity.key}\0{link.comment_excerpt}"
    digest = sha1(material.encode(), usedforsecurity=False).hexdigest()
    assert link.comment_hash == digest
    person.identity_key = identity.legacy_key
    link.comment_hash = sha256(link.comment_excerpt.encode()).hexdigest()
    db.commit()
    ids = _snapshot(db)
    run_stages_1_to_3(db, provider=provider, run_id=run_id)
    assert _snapshot(db) == ids
    assert person.identity_key == identity.key and link.comment_hash == digest


@pytest.mark.parametrize("rerun", [False, True])
def test_failure_rolls_back_ingestion_and_marks_run_failed(db: Session, rerun: bool) -> None:
    run_id = None
    if rerun:
        run_id = run_stages_1_to_3(db, provider=TestProvider(DATASET_PATH)).run_id
    before = _snapshot(db)
    post = PostRecord(url="https://example.invalid/new", author_name="Test", snippet=DEFAULT_PHRASE)
    stray = CommentRecord(post_url=POST_URL, commenter_name="Test", comment_text="Outside the run.")
    with pytest.raises(ProviderDataError, match="outside the requested run"):
        run_stages_1_to_3(db, provider=LocalProvider([post], [stray]), run_id=run_id)

    run = db.scalars(select(Run)).one()
    assert run.status == "failed" and run.stage == 3 and run.finished_at is not None
    assert run.stage_statuses == dict(
        zip(STAGES, ("completed", "completed", "failed"), strict=True)
    )
    assert any("traceability violation" in warning for warning in run.warnings_json)
    assert _snapshot(db) == before

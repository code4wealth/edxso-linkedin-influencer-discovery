from collections import Counter
from dataclasses import dataclass
from hashlib import sha1, sha256

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.db.models import LABELED_TEST_DATASET, Commenter, Post, PostCommentLink, Run
from app.pipeline.dedupe import CommenterGroup, group_commenters, normalize_url
from app.pipeline.discovery import utc_timestamp
from app.providers.base import DataProvider, ProviderDataError, sanitize_comment_fields
from app.providers.common import comment_count_warnings
from app.schemas.provider import PROFILE_FACT_FIELDS, CommentRecord, PostRecord


@dataclass(frozen=True, slots=True)
class ExtractionSummary:
    raw_comments: int
    commenters: int
    links: int
    merged_groups: int
    weak_identities: int
    warnings: list[str]


def _persist_commenters(
    session: Session, run: Run, groups: dict[str, CommenterGroup]
) -> dict[str, Commenter]:
    existing = {
        row.identity_key: row
        for row in session.scalars(select(Commenter).where(Commenter.run_id == run.id))
    }
    commenters: dict[str, Commenter] = {}
    for key, group in groups.items():
        row = existing.pop(key, None)
        if row is None and group.identity.legacy_key is not None:
            row = existing.pop(group.identity.legacy_key, None)
        if row is None:
            row = Commenter(run_id=run.id, identity_key=key)
            session.add(row)
        row.identity_key = key
        row.display_name = group.display_name
        row.headline = group.headline
        row.profile_url = group.identity.profile_url
        row.provider_profile_id = group.provider_id
        row.weak_identity = group.identity.weak
        # As with headlines, the last non-empty observation wins for each field.
        facts = {
            field: value
            for comment in group.comments
            for field in PROFILE_FACT_FIELDS
            if (value := getattr(comment, field))
        }
        row.profile_facts_json = facts or None
        for field in PROFILE_FACT_FIELDS:
            setattr(row, field, facts.get(field))
        row.is_test_record = run.data_source == LABELED_TEST_DATASET
        commenters[key] = row
    for stale in existing.values():
        session.delete(stale)
    session.flush()
    return commenters


def _persist_links(
    session: Session,
    run_id: str,
    desired: dict[tuple[str, str, str], tuple[CommentRecord, str]],
) -> None:
    rows = (
        select(PostCommentLink).where(PostCommentLink.run_id == run_id).order_by(PostCommentLink.id)
    )
    existing = {
        (row.commenter_id, row.post_id, row.comment_hash): row for row in session.scalars(rows)
    }
    for (commenter_id, post_id, digest), (comment, legacy_digest) in desired.items():
        row = existing.pop((commenter_id, post_id, digest), None)
        if row is None:
            row = existing.pop((commenter_id, post_id, legacy_digest), None)
        if row is None:
            row = PostCommentLink(run_id=run_id, commenter_id=commenter_id, post_id=post_id)
            session.add(row)
        row.comment_excerpt = comment.comment_text
        row.commented_at = utc_timestamp(comment.commented_at)
        row.comment_hash = digest
    for row in existing.values():
        session.delete(row)
    session.flush()


def _ensure_no_orphans(session: Session, run_id: str) -> None:
    has_link = exists().where(
        PostCommentLink.run_id == run_id, PostCommentLink.commenter_id == Commenter.id
    )
    orphan = select(Commenter.id).where(Commenter.run_id == run_id, ~has_link).limit(1)
    if session.scalar(orphan) is not None:
        raise ProviderDataError("A commenter has no post link in this run.")


def extract_comments(
    session: Session,
    run: Run,
    provider: DataProvider,
    records: dict[str, PostRecord],
    posts: dict[str, Post],
) -> ExtractionSummary:
    if posts.keys() != records.keys() or any(post.run_id != run.id for post in posts.values()):
        raise ProviderDataError("Extraction received posts outside the requested run.")
    raw, result = provider.fetch_comments(list(records.values()))
    if result.data_source != run.data_source:
        raise ProviderDataError("Comment data source does not match the run.")

    comments: list[CommentRecord] = []
    retrieved: Counter[str] = Counter()
    redactions = 0
    for record in raw:
        try:
            url = normalize_url(record.post_url)
        except ValueError:
            raise ProviderDataError("A comment references an invalid post URL.") from None
        if url not in posts:
            raise ProviderDataError("A comment references a post outside the requested run.")
        retrieved[url] += 1
        cleaned, count = sanitize_comment_fields(
            {
                "commenter_name": record.commenter_name,
                "headline": record.headline,
                "comment_text": record.comment_text,
                **{field: getattr(record, field) for field in PROFILE_FACT_FIELDS},
            }
        )
        if not cleaned["commenter_name"]:
            raise ProviderDataError("A commenter name is required after contact redaction.")
        redactions += count
        comments.append(record.model_copy(update={**cleaned, "post_url": url}))

    warnings = list(result.warnings)
    for url, post in posts.items():
        source_url = records[url].url
        post.comments_retrieved = retrieved[url]
        post.comment_count_reported = result.comment_counts_reported.get(
            source_url, records[url].expected_comment_count
        )
        post.comment_retrieval_unverified = source_url in result.comment_retrieval_unverified
        warnings.extend(
            comment_count_warnings(
                source_url,
                post.comments_retrieved,
                post.comment_count_reported,
                post.comment_retrieval_unverified,
            )
        )
    if redactions:
        warnings.append(f"Additional contact redactions before storage: {redactions}.")

    groups = group_commenters(comments)
    commenters = _persist_commenters(session, run, groups)
    links: dict[tuple[str, str, str], tuple[CommentRecord, str]] = {}
    occurrences: Counter[tuple[str, str, str]] = Counter()
    for key, group in groups.items():
        for comment in group.comments:
            pair = commenters[key].id, posts[comment.post_url].id
            excerpt = comment.comment_text
            occurrence_key = (*pair, excerpt)
            index = occurrences[occurrence_key]
            occurrences[occurrence_key] += 1
            # The occurrence suffix keeps identical repeated raw comment rows traceable.
            material = f"{excerpt}\0{index}" if index else excerpt
            digest = sha1(
                f"{pair[1]}\0{key}\0{material}".encode(), usedforsecurity=False
            ).hexdigest()
            links[(*pair, digest)] = (comment, sha256(material.encode()).hexdigest())
    _persist_links(session, run.id, links)
    _ensure_no_orphans(session, run.id)
    return ExtractionSummary(
        raw_comments=len(raw),
        commenters=len(commenters),
        links=len(links),
        merged_groups=sum(len(group.comments) > 1 for group in groups.values()),
        weak_identities=sum(row.weak_identity for row in commenters.values()),
        warnings=list(dict.fromkeys(warnings)),
    )

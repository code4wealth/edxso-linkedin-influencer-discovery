from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Post
from app.pipeline.dedupe import normalize_url
from app.providers.base import DataProvider, ProviderDataError, sanitize_comment_fields
from app.schemas.provider import PostRecord, ProviderResult

POST_LIMIT = 5


def utc_timestamp(value: datetime | None) -> datetime | None:
    """SQLite stores naive UTC; treat a timestamp without an offset as UTC."""
    if value is not None and value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def _posted_at_key(record: PostRecord) -> tuple[bool, datetime]:
    date = utc_timestamp(record.posted_at)
    return date is not None, date or datetime.min


def discover_posts(
    phrase: str, provider: DataProvider, limit: int = POST_LIMIT
) -> tuple[dict[str, PostRecord], ProviderResult]:
    candidates, result = provider.discover_posts(phrase, limit=limit)
    selected: dict[str, PostRecord] = {}
    for record in sorted(candidates, key=_posted_at_key, reverse=True):
        if record.phrase_match == "none":
            continue
        try:
            url = normalize_url(record.url)
        except ValueError:
            raise ProviderDataError("Discovery returned an invalid post URL.") from None
        selected.setdefault(url, record)
        if len(selected) == limit:
            break
    return selected, result


def persist_posts(session: Session, run_id: str, records: dict[str, PostRecord]) -> dict[str, Post]:
    existing = {row.url: row for row in session.scalars(select(Post).where(Post.run_id == run_id))}
    posts: dict[str, Post] = {}
    for url, record in records.items():
        row = existing.pop(url, None)
        if row is None:
            row = Post(run_id=run_id, url=url)
            session.add(row)
        row.author_name = record.author_name
        headline, _ = sanitize_comment_fields({"headline": record.author_headline})
        value = headline["headline"]
        row.author_headline = (value[:300].rstrip() or None) if isinstance(value, str) else None
        row.posted_at = utc_timestamp(record.posted_at)
        row.snippet = record.snippet
        row.provider_ref = record.provider_ref
        row.phrase_match = record.phrase_match
        row.comment_count_reported = record.expected_comment_count
        posts[url] = row
    for stale in existing.values():
        session.delete(stale)
    session.flush()
    return posts

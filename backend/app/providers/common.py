import re
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import BaseModel, ValidationError

from app.providers.base import ProviderDataError, sanitize_comment_fields
from app.schemas.provider import CommentRecord, PhraseMatch, PostRecord, ProviderResult

_HYPHENS = re.compile(r"[-\u2010-\u2015]")


def match_phrase(phrase: str, snippet: str) -> PhraseMatch:
    if phrase and phrase in snippet:
        return "exact"

    def normalize(text: str) -> str:
        return " ".join(_HYPHENS.sub("", text.casefold()).split())

    normalized = normalize(phrase)
    return "variant" if normalized and normalized in normalize(snippet) else "none"


def posted_at_key(post: PostRecord) -> tuple[bool, datetime]:
    date = post.posted_at
    if date is None:
        return False, datetime.min.replace(tzinfo=UTC)
    return True, date if date.tzinfo else date.replace(tzinfo=UTC)


def validate_record[T: BaseModel](model: type[T], raw: object, location: str) -> T:
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        # Field names only; validation errors can otherwise expose a payload.
        errors = exc.errors(include_input=False, include_context=False, include_url=False)
        field = errors[0]["loc"]
        label = field[0] if field and field[0] in model.model_fields else "record"
        raise ProviderDataError(f"{location}.{label}: {errors[0]['type']}.") from None


def parse_comment(raw: dict[str, object], location: str) -> tuple[CommentRecord, int]:
    cleaned, count = sanitize_comment_fields(raw)
    return validate_record(CommentRecord, cleaned, location), count


def select_posts(
    records: Sequence[PostRecord], phrase: str, limit: int, result: ProviderResult
) -> list[PostRecord]:
    if limit < 1:
        raise ValueError("Post limit must be at least 1.")
    matches = []
    unmatched = variants = 0
    for record in sorted(records, key=posted_at_key, reverse=True):
        match = match_phrase(phrase.strip(), record.snippet)
        if match == "none":
            unmatched += 1
        else:
            matches.append(record.model_copy(update={"phrase_match": match}))
    variants = sum(post.phrase_match == "variant" for post in matches[:limit])
    if unmatched:
        result.warnings.append(f"Skipped {unmatched} posts with phrase_match=none.")
    if variants:
        result.warnings.append(f"Selected {variants} posts with phrase_match=variant.")
    if len(matches) > limit:
        result.warnings.append(f"Only the {limit} most recent matching posts were kept.")
    if len(matches) < limit:
        result.warnings.append(f"Requested {limit} posts; only {len(matches)} are available.")
    return matches[:limit]


def report_comments(
    posts: Sequence[PostRecord],
    comments: Sequence[CommentRecord],
    redactions: int,
    result: ProviderResult,
) -> None:
    counts = Counter(comment.post_url for comment in comments)
    for post in posts:
        expected = post.expected_comment_count
        count = counts[post.url]
        if expected is not None and count < expected:
            result.warnings.append(f"{post.url}: retrieved {count} of {expected} comments.")
    if redactions:
        result.warnings.append(f"Contact redactions: {redactions} in comment text or headlines.")
    weak = sum(comment.weak_identity for comment in comments)
    if weak:
        result.warnings.append(f"Weak identity: {weak} comment(s) without a profile URL or ID.")

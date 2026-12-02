import re
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ValidationError

from app.providers.base import ProviderDataError, contains_contacts, sanitize_comment_fields
from app.schemas.provider import CommentRecord, PhraseMatch, PostRecord, ProviderResult

_DASH = r"[-\u2010-\u2015]"
_HYPHENS = re.compile(_DASH)
_LETTER_DIGIT_DASH = re.compile(rf"(?<=[^\W\d_]){_DASH}(?=\d)")
_WORD = re.compile(r"[^\W_]+")
_HASHTAG = re.compile(r"(?<!\w)#([\w\-\u2010-\u2015]+)")
_STOP_WORDS = frozenset("a an and as at by for from in is of on or the to with".split())


def _contains_phrase(text: str, phrase: str) -> bool:
    return bool(phrase and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


def match_phrase(phrase: str, snippet: str) -> PhraseMatch:
    if _contains_phrase(snippet, phrase):
        return "exact"

    def normalize(text: str) -> str:
        return " ".join(_HYPHENS.sub("", text.casefold()).split())

    if _contains_phrase(normalize(snippet), normalize(phrase)):
        return "variant"

    phrase_tokens = set(_WORD.findall(_LETTER_DIGIT_DASH.sub("", phrase.casefold()))) - _STOP_WORDS
    post_text = _LETTER_DIGIT_DASH.sub("", snippet.casefold())
    post_tokens = set(_WORD.findall(post_text))
    hashtags = _HASHTAG.findall(post_text)
    matched = {
        token
        for token in phrase_tokens
        if token in post_tokens
        or (len(token) > 1 and any(token in hashtag for hashtag in hashtags))
    }
    if not matched:
        return "none"
    return "tokens_all" if matched == phrase_tokens else "tokens_partial"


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
    phrase = phrase.strip()
    selected = [
        record.model_copy(update={"phrase_match": match_phrase(phrase, record.snippet)})
        for record in sorted(records, key=posted_at_key, reverse=True)[:limit]
    ]
    labels = Counter(post.phrase_match for post in selected)
    for label in ("variant", "tokens_partial", "none"):
        if count := labels[label]:
            noun = "post" if count == 1 else "posts"
            result.warnings.append(f"Selected {count} {noun} with phrase_match={label}.")
    if len(records) > limit:
        result.warnings.append(f"Only the {limit} most recent posts were kept.")
    if len(selected) < limit:
        result.warnings.append(f"Requested {limit} posts; only {len(selected)} are available.")
    return selected


def post_warning_label(url: str) -> str:
    # Query parameters and fragments may contain private identifiers.
    try:
        parts = urlsplit(url)
    except ValueError:
        return "Source post"
    if not parts.hostname or parts.username is not None:
        return "Source post"
    label = parts._replace(query="", fragment="").geturl()
    return "Source post" if contains_contacts(unquote(label)) else label


def comment_count_warnings(
    url: str, retrieved: int, reported: int | None, unverified: bool
) -> list[str]:
    label = post_warning_label(url)
    if reported is None:
        return [
            f"{label}: completeness unverified; reported comment count unknown "
            f"({retrieved} retrieved)."
        ]
    warnings = []
    if unverified:
        warnings.append(
            f"{label}: completeness unverified; vendor retrieval or totals are uncertain."
        )
    if retrieved < reported:
        warnings.append(f"{label}: retrieved {retrieved} of {reported} comments.")
    elif retrieved > reported:
        warnings.append(f"{label}: retrieved {retrieved} comments; source reported {reported}.")
    return warnings


def report_comments(
    posts: Sequence[PostRecord],
    comments: Sequence[CommentRecord],
    redactions: int,
    result: ProviderResult,
) -> None:
    counts = Counter(comment.post_url for comment in comments)
    for post in posts:
        result.warnings.extend(
            comment_count_warnings(
                post.url,
                counts[post.url],
                result.comment_counts_reported.get(post.url, post.expected_comment_count),
                post.url in result.comment_retrieval_unverified,
            )
        )
    if redactions:
        result.warnings.append(f"Contact redactions: {redactions} in comment records.")
    weak = sum(comment.weak_identity for comment in comments)
    if weak:
        result.warnings.append(f"Weak identity: {weak} comment(s) without a profile URL or ID.")

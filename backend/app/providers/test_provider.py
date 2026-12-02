from collections import Counter
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, ValidationInfo, field_validator

from app.config import get_settings
from app.providers.base import (
    DataProvider,
    ProviderDataError,
    ProviderNotConfigured,
    sanitize_comment_fields,
)
from app.providers.common import match_phrase, posted_at_key
from app.schemas.provider import (
    CommentRecord,
    NonEmptyText,
    PostRecord,
    ProviderResult,
)


class _TestDataset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_source: Literal["LABELED_TEST_DATASET"]
    phrase: NonEmptyText
    disclaimer: NonEmptyText
    posts: list[PostRecord]
    comments: list[CommentRecord]

    @field_validator("comments", mode="before")
    @classmethod
    def sanitize_comments(cls, rows: object, info: ValidationInfo) -> object:
        if not isinstance(rows, list):
            return rows
        sanitized: list[object] = []
        for row in rows:
            if isinstance(row, dict):
                cleaned, removed = sanitize_comment_fields(row)
                cleaned.pop("_test_case", None)
                sanitized.append(cleaned)
            else:
                sanitized.append(row)
                removed = 0
            if info.context is not None:
                info.context["redaction_counts"].append(removed)
        return sanitized


class TestProvider(DataProvider):
    """Read only the local, explicitly labeled synthetic fixture."""

    __test__ = False  # This provider is not a pytest test class.
    name = "test"

    def __init__(self, dataset_path: Path | None = None) -> None:
        self._dataset_path = (
            dataset_path if dataset_path is not None else get_settings().test_dataset_path
        )

    def is_configured(self) -> bool:
        return self._dataset_path.is_file()

    @cached_property
    def _snapshot(self) -> tuple[_TestDataset, Counter[str]]:
        if not self.is_configured():
            raise ProviderNotConfigured("Test dataset file is missing; check TEST_DATASET_PATH.")
        try:
            payload = self._dataset_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            raise ProviderDataError("The test dataset could not be read as UTF-8.") from None

        counts: list[int] = []
        try:
            dataset = _TestDataset.model_validate_json(
                payload, context={"redaction_counts": counts}
            )
        except ValidationError as exc:
            details = []
            for error in exc.errors(include_url=False, include_context=False, include_input=False):
                location = "".join(
                    f"[{part}]" if isinstance(part, int) else f".{part}" for part in error["loc"]
                ).lstrip(".")
                details.append(f"{location or 'dataset'}: {error['msg']}")
            raise ProviderDataError("Invalid test dataset: " + "; ".join(details)) from None

        post_urls: set[str] = set()
        for index, post in enumerate(dataset.posts):
            if post.url in post_urls:
                raise ProviderDataError(f"posts[{index}].url: duplicate post URL.")
            post_urls.add(post.url)

        redactions: Counter[str] = Counter()
        for index, (comment, count) in enumerate(zip(dataset.comments, counts, strict=True)):
            if comment.post_url not in post_urls:
                raise ProviderDataError(f"comments[{index}].post_url: no matching post in dataset.")
            redactions[comment.post_url] += count
        return dataset, redactions

    def discover_posts(
        self, phrase: str, limit: int = 5
    ) -> tuple[list[PostRecord], ProviderResult]:
        if limit < 1:
            raise ValueError("Post limit must be at least 1.")
        dataset, _ = self._snapshot
        result = ProviderResult(data_source=dataset.data_source)
        phrase = phrase.strip()
        labeled = [
            post.model_copy(
                update={
                    "phrase_match": match_phrase(phrase, post.snippet),
                    "data_source": dataset.data_source,
                }
            )
            for post in dataset.posts
        ]
        posts = sorted(
            (post for post in labeled if post.phrase_match != "none"),
            key=posted_at_key,
            reverse=True,
        )[:limit]
        if len(posts) < limit:
            result.warnings.append(f"Requested {limit} posts; only {len(posts)} are available.")

        for post in posts:
            if post.phrase_match != "exact":
                result.warnings.append(
                    f"{post.url}: phrase_match={post.phrase_match} (no exact match)."
                )
        return posts, result

    def fetch_comments(
        self, posts: Sequence[PostRecord]
    ) -> tuple[list[CommentRecord], ProviderResult]:
        dataset, redactions = self._snapshot
        result = ProviderResult(data_source=dataset.data_source)
        selected = dict.fromkeys(post.url for post in posts)
        known = {post.url: post for post in dataset.posts}
        if any(url not in known for url in selected):
            raise ProviderDataError("Requested post URL is not in the test dataset.")

        comments = [
            comment.model_copy(update={"data_source": dataset.data_source})
            for comment in dataset.comments
            if comment.post_url in selected
        ]
        retrieved = Counter(comment.post_url for comment in comments)
        for url in selected:
            expected = known[url].expected_comment_count
            if expected is not None and retrieved[url] < expected:
                result.warnings.append(f"{url}: retrieved {retrieved[url]} of {expected} comments.")

        count = sum(redactions[url] for url in selected)
        if count:
            result.warnings.append(f"Contact redactions: {count} in comment text or headlines.")
        weak_count = sum(comment.weak_identity for comment in comments)
        if weak_count:
            result.warnings.append(
                f"Weak identity: {weak_count} comment(s) without a profile URL or ID."
            )
        return comments, result

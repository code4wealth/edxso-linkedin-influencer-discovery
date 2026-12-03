from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence

from app.config import get_settings
from app.privacy import contains_contacts as contains_contacts
from app.privacy import redact_contact_details as redact_contact_details
from app.privacy import sanitize_text
from app.schemas.provider import PROFILE_FACT_FIELDS, CommentRecord, PostRecord, ProviderResult


class ProviderNotConfigured(RuntimeError):
    """The requested provider is missing its configuration or input file."""


class ProviderDataError(ValueError):
    """A provider input does not satisfy the adapter contract."""


class DataProvider(ABC):
    name: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Whether the provider has the inputs it needs."""

    @abstractmethod
    def discover_posts(
        self, phrase: str, limit: int = 5
    ) -> tuple[list[PostRecord], ProviderResult]:
        """Return recent post candidates, most recent first."""

    @abstractmethod
    def fetch_comments(
        self, posts: Sequence[PostRecord]
    ) -> tuple[list[CommentRecord], ProviderResult]:
        """Return sanitized comments linked to the requested posts."""


def sanitize_comment_fields(raw: Mapping[str, object]) -> tuple[dict[str, object], int]:
    """Clean raw text before schema validation can truncate and split contact details."""
    sanitized = dict(raw)
    redactions = 0
    for field in ("comment_text", "headline", "commenter_name", *PROFILE_FACT_FIELDS):
        value = raw.get(field)
        if not isinstance(value, str):
            continue  # Let the record model report malformed fields.
        value, count = sanitize_text(value)
        if field == "comment_text":
            value = value[: get_settings().comment_excerpt_max_chars].rstrip()
        sanitized[field] = (value or None) if field in PROFILE_FACT_FIELDS else value
        redactions += count
    return sanitized, redactions

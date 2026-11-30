import re
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence

from app.config import get_settings
from app.schemas.provider import CommentRecord, PostRecord, ProviderResult

_EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@(?:[\w-]+\.)+[\w-]+")
_PHONE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?|\d{2,4}[ .-]?)?"
    r"\d{3,4}[ .-]?\d{4}(?!\w)"
)


class ProviderNotConfigured(RuntimeError):
    """The requested provider is missing its configuration or input file."""


class ProviderDataError(ValueError):
    """A provider input does not satisfy the adapter contract."""


def redact_contacts(text: str) -> tuple[str, int]:
    text, emails = _EMAIL.subn(" ", text)
    text, phones = _PHONE.subn(" ", text)
    return text, emails + phones


def contains_contacts(text: str, *, identifier: bool = False) -> bool:
    # Numeric media/profile IDs are not contact phone numbers.
    return bool(_EMAIL.search(text) or (not identifier and _PHONE.search(text)))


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
    for field in ("comment_text", "headline"):
        value = raw.get(field)
        if not isinstance(value, str):
            continue  # Let the record model report malformed fields.
        value = "".join(
            " " if char.isspace() else char
            for char in value
            if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf"}
        )
        value, count = redact_contacts(value)
        value = " ".join(value.split())
        limit = get_settings().comment_excerpt_max_chars
        sanitized[field] = value[:limit].rstrip() if field == "comment_text" else value
        redactions += count
    return sanitized, redactions

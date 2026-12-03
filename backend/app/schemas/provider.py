from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    StringConstraints,
    computed_field,
    field_validator,
)

from app.privacy import sanitize_text

type PhraseMatch = Literal["exact", "variant", "tokens_all", "tokens_partial", "none"]
type DataSource = Literal["API", "SUPPLIED", "LABELED_TEST_DATASET"]
type SuppliedInput = Literal["configured_file", "explicit_file", "payload"]
type NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

DATA_SOURCE_LABELS = {
    "LABELED_TEST_DATASET": "Labeled test dataset (synthetic, not real LinkedIn data)",
    "SUPPLIED": "User-supplied export",
    "API": "Licensed provider data",
}
POST_SNIPPET_LIMIT = 300
COMMENT_TEXT_LIMIT = 280
PROFILE_FACT_FIELDS = ("role", "organization", "location")


class PostRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: NonEmptyText
    author_name: NonEmptyText
    author_headline: str | None = None
    posted_at: datetime | None = None
    snippet: str
    provider_ref: str | None = None
    expected_comment_count: NonNegativeInt | None = Field(
        default=None,
        validation_alias=AliasChoices("expected_comment_count", "comment_count_reported"),
    )
    phrase_match: PhraseMatch = "exact"
    data_source: DataSource | None = None

    @field_validator("author_name", mode="before")
    @classmethod
    def clean_author_name(cls, value: object) -> object:
        return sanitize_text(value)[0] if isinstance(value, str) else value

    @field_validator("snippet")
    @classmethod
    def clean_snippet(cls, value: str) -> str:
        text, _ = sanitize_text(value, compact=False)
        return text[:POST_SNIPPET_LIMIT]

    @field_validator("author_headline")
    @classmethod
    def clean_author_headline(cls, value: str | None) -> str | None:
        text, _ = sanitize_text(value or "")
        return text[:POST_SNIPPET_LIMIT].rstrip() or None


class CommentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    post_url: NonEmptyText
    commenter_name: NonEmptyText
    commenter_profile_url: str | None = None
    commenter_provider_id: str | None = None
    headline: str | None = None
    role: str | None = None
    organization: str | None = None
    location: str | None = None
    comment_text: str
    commented_at: datetime | None = None
    data_source: DataSource | None = None

    @field_validator("commenter_profile_url", "commenter_provider_id")
    @classmethod
    def blank_identity_to_none(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None

    @field_validator(*PROFILE_FACT_FIELDS)
    @classmethod
    def clean_profile_fact(cls, value: str | None) -> str | None:
        text, _ = sanitize_text(value or "")
        return text or None

    @field_validator("comment_text")
    @classmethod
    def clean_comment(cls, value: str) -> str:
        text, _ = sanitize_text(value)
        return text[:COMMENT_TEXT_LIMIT].rstrip()

    @computed_field
    @property
    def weak_identity(self) -> bool:
        """The provider could supply neither a profile URL nor an ID."""
        return self.commenter_profile_url is None and self.commenter_provider_id is None


class ProviderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_source: DataSource
    warnings: list[str] = Field(default_factory=list)
    comment_counts_reported: dict[str, NonNegativeInt] = Field(default_factory=dict)
    comment_retrieval_unverified: set[str] = Field(default_factory=set)

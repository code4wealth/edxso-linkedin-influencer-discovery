from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    StringConstraints,
    computed_field,
    field_validator,
)

type PhraseMatch = Literal["exact", "variant", "none"]
type DataSource = Literal["API", "SUPPLIED", "LABELED_TEST_DATASET"]
type NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

POST_SNIPPET_LIMIT = 300
COMMENT_TEXT_LIMIT = 280


class PostRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: NonEmptyText
    author_name: NonEmptyText
    author_headline: str | None = None
    posted_at: datetime | None = None
    snippet: str
    provider_ref: str | None = None
    expected_comment_count: NonNegativeInt | None = None
    phrase_match: PhraseMatch = "exact"
    data_source: DataSource | None = None

    @field_validator("snippet")
    @classmethod
    def truncate_snippet(cls, value: str) -> str:
        return value[:POST_SNIPPET_LIMIT]


class CommentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    post_url: NonEmptyText
    commenter_name: NonEmptyText
    commenter_profile_url: str | None = None
    commenter_provider_id: str | None = None
    headline: str | None = None
    comment_text: str
    commented_at: datetime | None = None
    data_source: DataSource | None = None

    @field_validator("commenter_profile_url", "commenter_provider_id")
    @classmethod
    def blank_identity_to_none(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None

    @field_validator("comment_text")
    @classmethod
    def truncate_comment(cls, value: str) -> str:
        return value[:COMMENT_TEXT_LIMIT]

    @computed_field
    @property
    def weak_identity(self) -> bool:
        """The provider could supply neither a profile URL nor an ID."""
        return self.commenter_profile_url is None and self.commenter_provider_id is None


class ProviderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_source: DataSource
    warnings: list[str] = Field(default_factory=list)

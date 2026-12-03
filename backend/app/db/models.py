from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

LABELED_TEST_DATASET = "LABELED_TEST_DATASET"


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    # SQLite stores naive datetimes. All stored timestamps represent UTC.
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("mode IN ('api', 'supplied', 'test')", name="ck_runs_mode"),
        CheckConstraint(
            f"(mode = 'test') = (data_source = '{LABELED_TEST_DATASET}')",
            name="ck_runs_test_data_source",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    phrase: Mapped[str] = mapped_column(String(200))
    data_source: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(24), default="running")
    stage: Mapped[int] = mapped_column(default=1)
    stage_statuses: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, server_default="{}")
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    config_json: Mapped[dict[str, int | float | str | bool]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    finished_at: Mapped[datetime | None]


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (
        UniqueConstraint("run_id", "url", name="uq_posts_run_url"),
        UniqueConstraint("run_id", "id", name="uq_posts_run_id"),
        CheckConstraint(
            "instr(snippet, char(0)) = 0 AND length(snippet) <= 300",
            name="ck_posts_snippet_length",
        ),
        CheckConstraint(
            "phrase_match IN ('exact', 'variant', 'tokens_all', 'tokens_partial', 'none')",
            name="ck_posts_phrase_match",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text)
    author_name: Mapped[str]
    author_headline: Mapped[str | None] = mapped_column(String(300))
    posted_at: Mapped[datetime | None]
    snippet: Mapped[str] = mapped_column(String(300))
    provider_ref: Mapped[str | None]
    phrase_match: Mapped[str] = mapped_column(String(14))
    comment_count_reported: Mapped[int | None]
    comments_retrieved: Mapped[int] = mapped_column(default=0)
    comment_retrieval_unverified: Mapped[bool] = mapped_column(default=False, server_default="0")


class Commenter(Base):
    __tablename__ = "commenters"
    __table_args__ = (
        UniqueConstraint("run_id", "identity_key", name="uq_commenters_run_identity"),
        UniqueConstraint("run_id", "id", name="uq_commenters_run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    identity_key: Mapped[str]
    profile_url: Mapped[str | None] = mapped_column(Text)
    provider_profile_id: Mapped[str | None]
    display_name: Mapped[str]
    headline: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None]
    organization: Mapped[str | None]
    location: Mapped[str | None]
    profile_facts_json: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))
    persona_label: Mapped[str | None]
    analysis_method: Mapped[str | None] = mapped_column(String(16))
    signals_json: Mapped[dict[str, bool | float | str | list[str]]] = mapped_column(
        JSON, default=dict
    )
    evidence_json: Mapped[dict[str, list[dict[str, str]]]] = mapped_column(JSON, default=dict)
    embedding_similarity: Mapped[float | None] = mapped_column(Float)
    best_anchor: Mapped[str | None]
    input_hash: Mapped[str | None] = mapped_column(String(64))
    uncertainty_notes: Mapped[str | None] = mapped_column(Text)
    llm_persona_score: Mapped[float | None] = mapped_column(Float)
    role_confidence: Mapped[float | None] = mapped_column(Float)
    multi_school_level: Mapped[int | None]
    comment_substance: Mapped[float | None] = mapped_column(Float)
    persona_fit: Mapped[float | None] = mapped_column(Float)
    multi_school_reach: Mapped[float | None] = mapped_column(Float)
    engagement_depth: Mapped[float | None] = mapped_column(Float)
    total_score: Mapped[float | None] = mapped_column(Float, index=True)
    rank: Mapped[int | None]
    explanation: Mapped[str | None] = mapped_column(Text)
    weak_identity: Mapped[bool] = mapped_column(default=False)
    needs_review: Mapped[bool] = mapped_column(default=False)
    is_test_record: Mapped[bool] = mapped_column(default=False)

    @property
    def has_rule_classification(self) -> bool:
        return bool(self.analysis_method and self.analysis_method.startswith("rules+"))


class PostCommentLink(Base):
    __tablename__ = "post_comment_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ("run_id", "post_id"),
            ("posts.run_id", "posts.id"),
            name="fk_links_run_post",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ("run_id", "commenter_id"),
            ("commenters.run_id", "commenters.id"),
            name="fk_links_run_commenter",
            ondelete="CASCADE",
        ),
        UniqueConstraint("post_id", "commenter_id", "comment_hash", name="uq_links_comment"),
        CheckConstraint(
            "instr(comment_excerpt, char(0)) = 0 AND length(comment_excerpt) <= 280",
            name="ck_links_excerpt_length",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[str] = mapped_column(String(36))
    commenter_id: Mapped[str] = mapped_column(String(36), index=True)
    comment_excerpt: Mapped[str] = mapped_column(String(280))
    commented_at: Mapped[datetime | None]
    comment_hash: Mapped[str] = mapped_column(String(64))


class LlmCacheEntry(Base):
    __tablename__ = "llm_cache"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[str | list[float] | dict[str, object]] = mapped_column(JSON)

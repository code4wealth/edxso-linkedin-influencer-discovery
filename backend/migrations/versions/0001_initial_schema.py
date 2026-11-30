"""Create the discovery run and traceability tables."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("phrase", sa.String(120), nullable=False),
        sa.Column("data_source", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime()),
        sa.CheckConstraint("mode IN ('api', 'supplied', 'test')", name="ck_runs_mode"),
        sa.CheckConstraint(
            "(mode = 'test') = (data_source = 'LABELED_TEST_DATASET')",
            name="ck_runs_test_data_source",
        ),
    )
    op.create_table(
        "posts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id", sa.String(36), sa.ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("author_name", sa.String(), nullable=False),
        sa.Column("posted_at", sa.DateTime(), nullable=False),
        sa.Column("snippet", sa.String(300), nullable=False),
        sa.Column("provider_ref", sa.String()),
        sa.Column("phrase_match", sa.String(8), nullable=False),
        sa.Column("comment_count_reported", sa.Integer()),
        sa.Column("comments_retrieved", sa.Integer(), nullable=False),
        sa.UniqueConstraint("run_id", "url", name="uq_posts_run_url"),
        sa.UniqueConstraint("run_id", "id", name="uq_posts_run_id"),
        sa.CheckConstraint(
            "instr(snippet, char(0)) = 0 AND length(snippet) <= 300",
            name="ck_posts_snippet_length",
        ),
        sa.CheckConstraint("phrase_match IN ('exact', 'semantic')", name="ck_posts_phrase_match"),
    )
    op.create_index("ix_posts_run_id", "posts", ["run_id"])
    op.create_table(
        "commenters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id", sa.String(36), sa.ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("identity_key", sa.String(), nullable=False),
        sa.Column("profile_url", sa.Text()),
        sa.Column("provider_profile_id", sa.String()),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("headline", sa.Text()),
        sa.Column("role", sa.String()),
        sa.Column("organization", sa.String()),
        sa.Column("location", sa.String()),
        sa.Column("persona_label", sa.String()),
        sa.Column("signals_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("embedding_similarity", sa.Float()),
        sa.Column("llm_persona_score", sa.Float()),
        sa.Column("role_confidence", sa.Float()),
        sa.Column("multi_school_level", sa.Integer()),
        sa.Column("comment_substance", sa.Float()),
        sa.Column("persona_fit", sa.Float()),
        sa.Column("multi_school_reach", sa.Float()),
        sa.Column("engagement_depth", sa.Float()),
        sa.Column("total_score", sa.Float()),
        sa.Column("rank", sa.Integer()),
        sa.Column("explanation", sa.Text()),
        sa.Column("weak_identity", sa.Boolean(), nullable=False),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("is_test_record", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("run_id", "identity_key", name="uq_commenters_run_identity"),
        sa.UniqueConstraint("run_id", "id", name="uq_commenters_run_id"),
    )
    op.create_index("ix_commenters_run_id", "commenters", ["run_id"])
    op.create_index("ix_commenters_total_score", "commenters", ["total_score"])
    op.create_table(
        "post_comment_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id", sa.String(36), sa.ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("post_id", sa.String(36), nullable=False),
        sa.Column("commenter_id", sa.String(36), nullable=False),
        sa.Column("comment_excerpt", sa.String(280), nullable=False),
        sa.Column("commented_at", sa.DateTime()),
        sa.Column("comment_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ("run_id", "post_id"),
            ("posts.run_id", "posts.id"),
            name="fk_links_run_post",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ("run_id", "commenter_id"),
            ("commenters.run_id", "commenters.id"),
            name="fk_links_run_commenter",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("post_id", "commenter_id", "comment_hash", name="uq_links_comment"),
        sa.CheckConstraint(
            "instr(comment_excerpt, char(0)) = 0 AND length(comment_excerpt) <= 280",
            name="ck_links_excerpt_length",
        ),
    )
    op.create_index("ix_post_comment_links_run_id", "post_comment_links", ["run_id"])
    op.create_index("ix_post_comment_links_commenter_id", "post_comment_links", ["commenter_id"])


def downgrade() -> None:
    op.drop_table("post_comment_links")
    op.drop_table("commenters")
    op.drop_table("posts")
    op.drop_table("runs")

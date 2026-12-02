"""Record when pagination or conflicting vendor totals prevent verification."""

import sqlalchemy as sa
from alembic import op

revision = "0007_comment_retrieval"
down_revision = "0006_analysis_method"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "posts",
        sa.Column("comment_retrieval_unverified", sa.Boolean(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("posts", "comment_retrieval_unverified")

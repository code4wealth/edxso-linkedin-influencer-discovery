"""Keep explicit profile facts separate from analysis output."""

import sqlalchemy as sa
from alembic import op

revision = "0008_profile_facts"
down_revision = "0007_comment_retrieval"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("commenters", sa.Column("profile_facts_json", sa.JSON(), nullable=True))
    op.execute(
        "UPDATE commenters SET weak_identity = 0 "
        "WHERE weak_identity = 1 AND provider_profile_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("commenters", "profile_facts_json")

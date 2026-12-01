"""Store the optional supplied post author headline."""

import sqlalchemy as sa
from alembic import op

revision = "0004_post_author_headline"
down_revision = "0003_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("author_headline", sa.String(300)))


def downgrade() -> None:
    op.drop_column("posts", "author_headline")

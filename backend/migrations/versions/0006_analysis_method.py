"""Record the method used to analyze each commenter."""

import sqlalchemy as sa
from alembic import op

revision = "0006_analysis_method"
down_revision = "0005_phrase_match_levels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("commenters", sa.Column("analysis_method", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("commenters", "analysis_method")

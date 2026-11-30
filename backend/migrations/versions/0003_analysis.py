"""Add analysis provenance and run-scoped model result caching."""

import sqlalchemy as sa
from alembic import op

revision = "0003_analysis"
down_revision = "0002_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("commenters", sa.Column("best_anchor", sa.String()))
    op.add_column("commenters", sa.Column("input_hash", sa.String(64)))
    op.add_column("commenters", sa.Column("uncertainty_notes", sa.Text()))
    op.create_table(
        "llm_cache",
        sa.Column(
            "run_id", sa.String(36), sa.ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("payload", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("llm_cache")
    with op.batch_alter_table("commenters") as batch:
        for name in ("uncertainty_notes", "input_hash", "best_anchor"):
            batch.drop_column(name)

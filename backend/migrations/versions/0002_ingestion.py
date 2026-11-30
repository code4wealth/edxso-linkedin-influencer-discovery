"""Record ingestion progress and support the adapter's post and phrase fields."""

import sqlalchemy as sa
from alembic import op

revision = "0002_ingestion"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def change_matches(old: str, new: str, *, nullable: bool) -> None:
    # Remove the old CHECK before translating rows, then validate the replacement constraint.
    with op.batch_alter_table("posts") as batch:
        batch.drop_constraint("ck_posts_phrase_match", type_="check")
        batch.alter_column("posted_at", existing_type=sa.DateTime(), nullable=nullable)
    op.execute(
        sa.text("UPDATE posts SET phrase_match = :new WHERE phrase_match = :old").bindparams(
            old=old, new=new
        )
    )
    with op.batch_alter_table("posts") as batch:
        batch.create_check_constraint(
            "ck_posts_phrase_match", f"phrase_match IN ('exact', '{new}')"
        )


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.alter_column("phrase", existing_type=sa.String(120), type_=sa.String(200))
        batch.add_column(
            sa.Column("stage_statuses", sa.JSON(), nullable=False, server_default="{}")
        )
    change_matches("semantic", "variant", nullable=True)


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(sa.text("SELECT 1 FROM posts WHERE posted_at IS NULL LIMIT 1"))
        .first()
    ):
        raise RuntimeError("Cannot downgrade while undated posts exist.")
    change_matches("variant", "semantic", nullable=False)
    with op.batch_alter_table("runs") as batch:
        batch.drop_column("stage_statuses")
        batch.alter_column("phrase", existing_type=sa.String(200), type_=sa.String(120))

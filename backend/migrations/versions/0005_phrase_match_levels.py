"""Allow token match levels and unmatched supplied or API posts."""

import sqlalchemy as sa
from alembic import op

revision = "0005_phrase_match_levels"
down_revision = "0004_post_author_headline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("posts") as batch:
        batch.drop_constraint("ck_posts_phrase_match", type_="check")
        batch.alter_column("phrase_match", existing_type=sa.String(8), type_=sa.String(14))
        batch.create_check_constraint(
            "ck_posts_phrase_match",
            "phrase_match IN ('exact', 'variant', 'tokens_all', 'tokens_partial', 'none')",
        )


def downgrade() -> None:
    query = sa.text("SELECT 1 FROM posts WHERE phrase_match NOT IN ('exact', 'variant') LIMIT 1")
    if op.get_bind().execute(query).first():
        raise RuntimeError("Cannot downgrade while posts use the new phrase match levels.")
    with op.batch_alter_table("posts") as batch:
        batch.drop_constraint("ck_posts_phrase_match", type_="check")
        batch.alter_column("phrase_match", existing_type=sa.String(14), type_=sa.String(8))
        batch.create_check_constraint(
            "ck_posts_phrase_match", "phrase_match IN ('exact', 'variant')"
        )

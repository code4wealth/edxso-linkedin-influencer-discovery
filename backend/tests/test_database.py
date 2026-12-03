from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import LABELED_TEST_DATASET, Commenter, Post, PostCommentLink, Run, utc_now
from app.db.session import create_database_engine
from app.schemas.results import post_view


def seed_run(db: Session) -> tuple[Run, Post, Commenter]:
    run = Run(phrase="K12 B2B Sales", mode="test", data_source=LABELED_TEST_DATASET)
    db.add(run)
    db.flush()
    post = Post(
        run_id=run.id,
        url="https://fixture.invalid/post/1",
        author_name="Synthetic Fixture Author",
        posted_at=utc_now(),
        snippet="K12 B2B Sales fixture post.",
        phrase_match="exact",
    )
    commenter = Commenter(
        run_id=run.id,
        identity_key="fixture:1",
        display_name="Synthetic Fixture Commenter",
        is_test_record=True,
        weak_identity=True,
    )
    db.add_all([post, commenter])
    db.flush()
    return run, post, commenter


def test_initial_migration_round_trip(database_path: Path, migration_config: Config) -> None:
    command.upgrade(migration_config, "head")
    command.check(migration_config)
    expected_tables = {"runs", "posts", "commenters", "post_comment_links", "llm_cache"}
    engine = create_database_engine(database_path)
    try:
        assert expected_tables <= set(inspect(engine).get_table_names())
        command.downgrade(migration_config, "base")
        assert expected_tables.isdisjoint(inspect(engine).get_table_names())
        command.upgrade(migration_config, "head")
        assert expected_tables <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_ingestion_migration_preserves_existing_links(
    database_path: Path, migration_config: Config
) -> None:
    command.upgrade(migration_config, "0001_initial_schema")
    engine = create_database_engine(database_path)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("""
                INSERT INTO runs
                    (id, phrase, data_source, mode, status, stage, warnings_json,
                     config_json, created_at)
                VALUES ('r', 'fixture', 'LABELED_TEST_DATASET', 'test', 'running', 3,
                        '[]', '{}', '2025-01-01')
            """)
            connection.exec_driver_sql("""
                INSERT INTO posts
                    (id, run_id, url, author_name, posted_at, snippet, phrase_match,
                     comments_retrieved)
                VALUES ('p', 'r', 'https://example.invalid/p', 'Fixture', '2025-01-01',
                        'Snippet', 'semantic', 1)
            """)
            connection.exec_driver_sql("""
                INSERT INTO commenters
                    (id, run_id, identity_key, display_name, signals_json,
                     evidence_json, weak_identity, needs_review, is_test_record,
                     provider_profile_id)
                VALUES ('c', 'r', 'fixture', 'Fixture', '{}', '{}', 1, 0, 1, 'fixture-id')
            """)
            connection.exec_driver_sql("""
                INSERT INTO post_comment_links
                    (id, run_id, post_id, commenter_id, comment_excerpt, comment_hash)
                VALUES ('l', 'r', 'p', 'c', 'Fixture', 'fixture')
            """)
        command.upgrade(migration_config, "head")
        with Session(engine) as session:
            post = session.get(Post, "p")
            assert post.phrase_match == "variant"
            assert post.comments_retrieved == 1
            assert post_view(post)["comment_completeness"] == "completeness unverified"
            assert session.get(Run, "r").stage_statuses == {}
            commenter = session.get(Commenter, "c")
            assert not commenter.weak_identity and commenter.profile_facts_json is None
            assert session.get(PostCommentLink, "l").commenter_id == "c"
        command.downgrade(migration_config, "0001_initial_schema")
        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql("SELECT phrase_match FROM posts").scalar() == "semantic"
            )
            assert connection.exec_driver_sql("SELECT id FROM post_comment_links").scalar() == "l"
    finally:
        engine.dispose()


def test_link_persists_and_run_deletion_cascades(db: Session) -> None:
    run, post, commenter = seed_run(db)
    db.add(
        PostCommentLink(
            run_id=run.id,
            post_id=post.id,
            commenter_id=commenter.id,
            comment_excerpt="Synthetic fixture excerpt.",
            comment_hash="fixture-link-1",
        )
    )
    db.commit()

    link = db.scalars(select(PostCommentLink)).one()
    assert (link.post_id, link.commenter_id) == (post.id, commenter.id)

    db.delete(run)
    db.commit()

    for model in (Post, Commenter, PostCommentLink):
        assert db.scalars(select(model)).all() == []


@pytest.mark.parametrize("mismatch", ["post", "commenter", "missing_post", "missing_commenter"])
def test_links_reject_missing_or_cross_run_parents(db: Session, mismatch: str) -> None:
    run, post, commenter = seed_run(db)
    _, other_post, other_commenter = seed_run(db)
    post_id = {"post": other_post.id, "missing_post": "absent"}.get(mismatch, post.id)
    commenter_id = {"commenter": other_commenter.id, "missing_commenter": "absent"}.get(
        mismatch, commenter.id
    )
    db.add(
        PostCommentLink(
            run_id=run.id,
            post_id=post_id,
            commenter_id=commenter_id,
            comment_excerpt="Synthetic fixture excerpt.",
            comment_hash="fixture-link-2",
        )
    )
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        db.flush()


@pytest.mark.parametrize("excerpt", ["x" * 281, "\x00" + "x" * 280])
def test_comment_excerpt_limit_is_enforced_by_sqlite(db: Session, excerpt: str) -> None:
    run, post, commenter = seed_run(db)
    db.add(
        PostCommentLink(
            run_id=run.id,
            post_id=post.id,
            commenter_id=commenter.id,
            comment_excerpt=excerpt,
            comment_hash="fixture-link-3",
        )
    )
    with pytest.raises(IntegrityError, match="ck_links_excerpt_length"):
        db.flush()


def test_test_mode_requires_labeled_data_source(db: Session) -> None:
    db.add(Run(phrase="K12 B2B Sales", mode="test", data_source="supplied"))
    with pytest.raises(IntegrityError, match="ck_runs_test_data_source"):
        db.flush()

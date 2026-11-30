from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import LABELED_TEST_DATASET, Commenter, Post, PostCommentLink, Run, utc_now
from app.db.session import create_database_engine


@pytest.fixture
def database_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "data" / "test.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    get_settings.cache_clear()
    try:
        yield path
    finally:
        get_settings.cache_clear()


@pytest.fixture
def migration_config() -> Config:
    return Config(Path(__file__).resolve().parents[1] / "alembic.ini")


@pytest.fixture
def db(database_path: Path, migration_config: Config) -> Iterator[Session]:
    command.upgrade(migration_config, "head")
    engine = create_database_engine(database_path)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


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
    expected_tables = {"runs", "posts", "commenters", "post_comment_links"}
    engine = create_database_engine(database_path)
    try:
        assert expected_tables <= set(inspect(engine).get_table_names())
        command.downgrade(migration_config, "base")
        assert expected_tables.isdisjoint(inspect(engine).get_table_names())
        command.upgrade(migration_config, "head")
        assert expected_tables <= set(inspect(engine).get_table_names())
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


@pytest.mark.parametrize("mismatch", ["post", "commenter"])
def test_links_cannot_cross_runs(db: Session, mismatch: str) -> None:
    run, post, commenter = seed_run(db)
    _, other_post, other_commenter = seed_run(db)
    db.add(
        PostCommentLink(
            run_id=run.id,
            post_id=other_post.id if mismatch == "post" else post.id,
            commenter_id=other_commenter.id if mismatch == "commenter" else commenter.id,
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

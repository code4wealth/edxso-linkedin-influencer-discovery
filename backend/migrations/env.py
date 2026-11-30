from alembic import context

from app.config import get_settings
from app.db.models import Base
from app.db.session import create_database_engine


def run_migrations_offline() -> None:
    context.configure(dialect_name="sqlite", target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_database_engine(get_settings().database_path)
    try:
        with engine.connect() as connection:
            # A SQLite batch rebuild drops the old table. Do not cascade that drop into children.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
            try:
                with connection.begin():
                    connection.exec_driver_sql("BEGIN")
                    context.configure(
                        connection=connection, target_metadata=Base.metadata, render_as_batch=True
                    )
                    with context.begin_transaction():
                        context.run_migrations()
                    if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
                        raise RuntimeError("Migration would leave invalid foreign keys.")
            finally:
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

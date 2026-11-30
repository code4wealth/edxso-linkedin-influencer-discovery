from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Run, utc_now
from app.pipeline.orchestrator import ACTIVE_STATUSES


def list_runs(session: Session) -> list[Run]:
    return list(session.scalars(select(Run).order_by(Run.created_at.desc(), Run.id)))


def purge_runs(
    session: Session, *, run_id: str | None = None, older_than_days: int | None = None
) -> int:
    if run_id is not None and older_than_days is not None:
        raise ValueError("Choose a run ID or a retention age, not both.")
    stmt = delete(Run).where(Run.status.not_in(ACTIVE_STATUSES))
    if run_id is not None:
        stmt = stmt.where(Run.id == run_id)
    else:
        days = older_than_days if older_than_days is not None else get_settings().retention_days
        if days < 1:
            raise ValueError("Retention age must be at least one day.")
        stmt = stmt.where(Run.created_at < utc_now() - timedelta(days=min(days, 365000)))
    count = len(session.scalars(stmt.returning(Run.id)).all())
    session.commit()
    return count

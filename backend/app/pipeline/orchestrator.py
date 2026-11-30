import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from time import monotonic

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.audit import database_has_contacts
from app.config import get_settings
from app.db.models import Run, utc_now
from app.llm.client import LlmClient, LlmClientError, ModelHTTPError
from app.pipeline.analysis import analyze_run
from app.pipeline.ranking import rank_run
from app.pipeline.runner import (
    DEFAULT_PHRASE,
    SOURCE_BY_MODE,
    STAGES,
    RunSummary,
    normalize_phrase,
    run_stages_1_to_3,
)
from app.providers.base import DataProvider, ProviderDataError, ProviderNotConfigured
from app.providers.registry import get_provider

PIPELINE_STAGES = (*STAGES, "analysis", "ranking")
ACTIVE_STATUSES = ("queued", "running")
_progress: dict[str, tuple[int, dict[str, str]]] = {}
_lock = Lock()
_log = logging.getLogger(__name__)

type ClientFactory = Callable[[Session, str], LlmClient]


class PipelineError(RuntimeError):
    """An error with a public, payload-free message."""


@dataclass(frozen=True, slots=True)
class PipelineResult:
    ingestion: RunSummary
    needs_review: int
    model_calls: int
    token_usage: dict[str, int]


def progress_for(run: Run) -> tuple[int, dict[str, str]]:
    with _lock:
        if run.status == "running" and run.id in _progress:
            return _progress[run.id]
    return run.stage, run.stage_statuses


def create_run(
    session: Session,
    phrase: str,
    mode: str,
    posts_per_run: int | None = None,
    *,
    awaiting_data: bool = False,
) -> str:
    limit = posts_per_run if posts_per_run is not None else get_settings().posts_per_run
    if mode not in SOURCE_BY_MODE or limit < 1:
        raise ValueError("Invalid data mode or post limit.")
    row = Run(
        phrase=normalize_phrase(phrase),
        mode=mode,
        data_source=SOURCE_BY_MODE[mode],
        status="awaiting_data" if awaiting_data else "queued",
        stage=1,
        stage_statuses=dict.fromkeys(PIPELINE_STAGES, "pending"),
        config_json={"posts_per_run": limit},
    )
    session.add(row)
    session.flush()
    run_id = row.id
    session.commit()
    return run_id


def transition_run(session: Session, run_id: str, before: str, after: str) -> bool:
    changed = (
        session.scalar(
            update(Run)
            .where(Run.id == run_id, Run.status == before)
            .values(status=after)
            .returning(Run.id)
        )
        is not None
    )
    session.commit()
    return changed


def model_client(session: Session, run_id: str) -> LlmClient:
    return LlmClient(session, run_id)


def run_pipeline(
    session: Session,
    *,
    run_id: str | None = None,
    phrase: str = DEFAULT_PHRASE,
    provider: DataProvider | None = None,
    posts_per_run: int | None = None,
    client_factory: ClientFactory | None = None,
) -> PipelineResult:
    """Publish progress without committing data until all five stages succeed."""
    if run_id is None:
        provider = provider or get_provider()
        run_id = create_run(session, phrase, provider.name, posts_per_run)
    if not transition_run(session, run_id, "queued", "running"):
        raise PipelineError("Run is not queued.")

    stage = 1
    statuses = dict.fromkeys(PIPELINE_STAGES, "pending")

    def progress(number: int, changes: dict[str, str]) -> None:
        nonlocal stage
        stage = number
        statuses.update(changes)
        with _lock:
            _progress[run_id] = (stage, statuses.copy())

    client = None
    try:
        run = session.get(Run, run_id)
        assert run is not None  # Active runs cannot be purged.
        summary = run_stages_1_to_3(
            session,
            provider=provider or get_provider(run.mode),
            run_id=run_id,
            commit=False,
            progress=progress,
        )
        progress(4, {"analysis": "running"})
        client = (client_factory or model_client)(session, run_id)
        if run.mode == "test":
            client.deadline = monotonic() + 110
            client.max_calls = min(client.max_calls or 59, 59)
        reviews = analyze_run(session, run_id, client, commit=False)
        progress(5, {"analysis": "completed", "ranking": "running"})
        rank_run(session, run_id, client=client, commit=False)
        if database_has_contacts(session, run_id):
            raise PipelineError("Run contains contact details outside the permitted fields.")
        statuses["ranking"] = "completed"
        run.stage_statuses = statuses.copy()
        run.config_json = {**run.config_json, "token_usage": client.token_usage.copy()}
        run.finished_at = utc_now()
        session.commit()
        _log.info(
            "run_id=%s posts=%d commenters=%d",
            run_id,
            summary.counts.posts,
            summary.counts.commenters,
        )
        return PipelineResult(summary, reviews, client.call_count, client.token_usage.copy())
    except Exception as error:
        session.rollback()
        if isinstance(error, PipelineError):
            message = str(error)
        elif isinstance(error, LlmClientError):
            message = str(error)
            if isinstance(error, ModelHTTPError):
                _log.warning("run_id=%s http_status=%d", run_id, error.status)
        elif isinstance(error, (ProviderNotConfigured, ProviderDataError)):
            message = "Provider input is invalid or the provider is not configured."
        else:
            message = "Pipeline could not complete."
        run = session.get(Run, run_id)
        assert run is not None
        statuses[PIPELINE_STAGES[stage - 1]] = "failed"
        run.status, run.stage, run.stage_statuses = "failed", stage, statuses
        run.finished_at = utc_now()
        run.warnings_json = [message]
        session.commit()
        _log.warning("run_id=%s failed_stage=%d", run_id, stage)
        raise PipelineError(message) from None
    finally:
        if client is not None:
            _log.info(
                "run_id=%s model_calls=%d prompt_tokens=%d completion_tokens=%d total_tokens=%d",
                run_id,
                client.call_count,
                client.token_usage["prompt_tokens"],
                client.token_usage["completion_tokens"],
                client.token_usage["total_tokens"],
            )
        with _lock:
            _progress.pop(run_id, None)

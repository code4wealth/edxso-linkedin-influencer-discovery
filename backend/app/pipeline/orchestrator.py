import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from threading import Lock

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.audit import database_has_contacts
from app.config import get_settings
from app.db.models import Commenter, Post, PostCommentLink, Run, utc_now
from app.llm.client import LlmClient, LlmClientError, ModelHTTPError
from app.pipeline.analysis import analyze_run
from app.pipeline.ranking import rank_run
from app.pipeline.runner import (
    DEFAULT_PHRASE,
    SOURCE_BY_MODE,
    STAGES,
    RunCounts,
    RunSummary,
    normalize_phrase,
    run_stages_1_to_3,
)
from app.providers.base import DataProvider, ProviderDataError, ProviderNotConfigured
from app.providers.registry import get_provider
from app.schemas.provider import SuppliedInput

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
    supplied_input: SuppliedInput | None = None,
) -> str:
    limit = posts_per_run if posts_per_run is not None else get_settings().posts_per_run
    if mode not in SOURCE_BY_MODE or limit < 1:
        raise ValueError("Invalid data mode or post limit.")
    config: dict[str, object] = {"posts_per_run": limit}
    if mode == "supplied" and supplied_input is not None:
        config["supplied_input"] = supplied_input
    row = Run(
        phrase=normalize_phrase(phrase),
        mode=mode,
        data_source=SOURCE_BY_MODE[mode],
        status="awaiting_data" if awaiting_data else "queued",
        stage=1,
        stage_statuses=dict.fromkeys(PIPELINE_STAGES, "pending"),
        config_json=config,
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


def _stored_ingestion(session: Session, run: Run) -> RunSummary:
    posts, raw_comments = session.execute(
        select(func.count(Post.id), func.coalesce(func.sum(Post.comments_retrieved), 0)).where(
            Post.run_id == run.id
        )
    ).one()
    people = session.execute(
        select(Commenter.weak_identity, func.count(PostCommentLink.id))
        .outerjoin(
            PostCommentLink,
            (PostCommentLink.run_id == Commenter.run_id)
            & (PostCommentLink.commenter_id == Commenter.id),
        )
        .where(Commenter.run_id == run.id)
        .group_by(Commenter.id)
    ).all()
    return RunSummary(
        run.id,
        RunCounts(
            posts=posts,
            raw_comments=raw_comments,
            commenters=len(people),
            links=sum(links for _, links in people),
            merged_groups=sum(links > 1 for _, links in people),
            weak_identities=sum(weak for weak, _ in people),
        ),
        run.warnings_json,
    )


def run_pipeline(
    session: Session,
    *,
    run_id: str | None = None,
    phrase: str = DEFAULT_PHRASE,
    provider: DataProvider | None = None,
    posts_per_run: int | None = None,
    supplied_input: SuppliedInput | None = None,
    client_factory: ClientFactory | None = None,
    resume: bool = False,
) -> PipelineResult:
    """Publish progress and commit a completed ranked or no-match run atomically."""
    if resume:
        # Lock the snapshot for the transaction so readers keep seeing the last ranked version.
        claim = (
            update(Run)
            .where(Run.id == run_id, Run.status == "completed", Run.stage == 5)
            .values(status="completed")
            .returning(Run.id)
        )
        if run_id is None or session.scalar(claim) is None:
            session.rollback()
            raise PipelineError("A completed ranked run is required to resume.")
    else:
        if run_id is None:
            provider = provider or get_provider()
            run_id = create_run(
                session, phrase, provider.name, posts_per_run, supplied_input=supplied_input
            )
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
        if resume:
            summary = _stored_ingestion(session, run)
            statuses.update(run.stage_statuses)
        else:
            summary = run_stages_1_to_3(
                session,
                provider=provider or get_provider(run.mode),
                run_id=run_id,
                commit=False,
                progress=progress,
            )
            if summary.no_match_message:
                if database_has_contacts(session, run_id):
                    raise PipelineError(
                        "Run contains contact details outside the permitted fields."
                    )
                run.stage_statuses = {**statuses, "analysis": "skipped", "ranking": "skipped"}
                session.commit()
                return PipelineResult(
                    summary,
                    0,
                    0,
                    dict.fromkeys(("prompt_tokens", "completion_tokens", "total_tokens"), 0),
                )
        progress(4, {"analysis": "running"})
        client = (client_factory or model_client)(session, run_id)
        if run.mode == "test":
            client.deadline = client.clock() + 110
            client.max_calls = min(client.max_calls or 59, 59)
        reviews = analyze_run(session, run_id, client, resume=resume, commit=False)
        progress(5, {"analysis": "completed", "ranking": "running"})
        ranking_settings = (
            client.settings.model_copy(update={"explain_with_llm": False}) if resume else None
        )
        rank_run(session, run_id, client=client, settings=ranking_settings, commit=False)
        if database_has_contacts(session, run_id):
            raise PipelineError("Run contains contact details outside the permitted fields.")
        statuses["ranking"] = "completed"
        run.stage_statuses = statuses.copy()
        token_usage = client.token_usage.copy()
        if resume and isinstance(previous_usage := run.config_json.get("token_usage"), dict):
            token_usage = {
                key: previous_usage.get(key, 0) + count for key, count in token_usage.items()
            }
        run.config_json = {**run.config_json, "token_usage": token_usage}
        run.finished_at = utc_now()
        session.commit()
        _log.info(
            "run_id=%s posts=%d commenters=%d",
            run_id,
            summary.counts.posts,
            summary.counts.commenters,
        )
        return PipelineResult(
            replace(summary, warnings=run.warnings_json),
            reviews,
            client.call_count,
            client.token_usage.copy(),
        )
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
        if not resume:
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

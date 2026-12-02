from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Commenter, Post, PostCommentLink, Run
from app.db.runs import list_runs, purge_runs
from app.db.session import get_session, get_session_factory
from app.pipeline.export import ExportError, ExportFormat, RunNotFound, load_snapshot
from app.pipeline.orchestrator import PipelineError, create_run, run_pipeline, transition_run
from app.pipeline.runner import DEFAULT_PHRASE, SOURCE_BY_MODE, normalize_phrase
from app.providers.base import DataProvider, ProviderDataError
from app.providers.registry import get_provider
from app.providers.supplied_provider import SuppliedProvider
from app.schemas.analysis import PersonaLabel
from app.schemas.provider import DATA_SOURCE_LABELS
from app.schemas.results import commenter_view, iso_utc, post_view, run_view

router = APIRouter(prefix="/api")
type Mode = Literal["test", "api", "supplied"]
Db = Annotated[Session, Depends(get_session)]


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phrase: str = DEFAULT_PHRASE
    mode: Mode
    posts_per_run: int | None = Field(default=None, gt=0)
    supplied_data: dict[str, object] | None = None
    use_configured_supplied_file: bool = False


class PurgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    older_than_days: int | None = Field(default=None, gt=0)


def require_run(db: Session, run_id: str) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def _work(run_id: str, provider: DataProvider) -> None:
    with get_session_factory()() as session:
        try:
            run_pipeline(session, run_id=run_id, provider=provider)
        except PipelineError:
            return  # Safe failure details already persisted by the orchestrator.


@router.get("/providers")
def providers() -> list[dict[str, object]]:
    result = []
    for mode, source in SOURCE_BY_MODE.items():
        try:
            configured = get_provider(mode).is_configured()
        except ProviderDataError:
            configured = False
        result.append(
            {
                "mode": mode,
                "configured": configured,
                "data_source": source,
                "data_source_label": DATA_SOURCE_LABELS[source],
            }
        )
    return result


@router.post("/runs", status_code=202)
@router.post("/discover", status_code=202)
def start(request: RunRequest, db: Db, jobs: BackgroundTasks) -> dict[str, str]:
    try:
        phrase = normalize_phrase(request.phrase)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    configured_file = request.use_configured_supplied_file
    if request.supplied_data is not None and request.mode != "supplied":
        raise HTTPException(422, "supplied_data requires supplied mode.")
    if configured_file and request.mode != "supplied":
        raise HTTPException(422, "The configured supplied file requires supplied mode.")
    if configured_file and request.supplied_data is not None:
        raise HTTPException(422, "Choose the configured file or an inline payload.")
    waiting = request.mode == "supplied" and request.supplied_data is None and not configured_file
    provider = None
    if not waiting:
        try:
            provider = (
                SuppliedProvider({"phrase": phrase, **request.supplied_data})
                if request.supplied_data is not None
                else get_provider(request.mode)
            )
        except ProviderDataError:
            raise HTTPException(400, "Invalid provider configuration.") from None
        if not provider.is_configured():
            raise HTTPException(400, "Provider is not configured for this mode.")
    run_id = create_run(
        db,
        phrase,
        request.mode,
        request.posts_per_run,
        awaiting_data=waiting,
        supplied_input="configured_file" if configured_file else "payload",
    )
    if provider is not None:
        jobs.add_task(_work, run_id, provider)
    return {"run_id": run_id}


@router.post("/runs/{run_id}/supplied", status_code=202)
def upload(run_id: str, data: dict[str, object], db: Db, jobs: BackgroundTasks) -> dict[str, str]:
    run = require_run(db, run_id)
    if run.mode != "supplied" or run.status != "awaiting_data":
        raise HTTPException(409, "Run is not awaiting supplied data.")
    provider = SuppliedProvider({"phrase": run.phrase, **data})
    if not transition_run(db, run_id, "awaiting_data", "queued"):
        raise HTTPException(409, "Run is not awaiting supplied data.")
    jobs.add_task(_work, run_id, provider)
    return {"run_id": run_id}


@router.get("/runs")
def runs(db: Db) -> list[dict[str, object]]:
    return [run_view(run) for run in list_runs(db)]


@router.get("/runs/{run_id}")
def detail(run_id: str, db: Db) -> dict[str, object]:
    return run_view(require_run(db, run_id))


@router.get("/runs/{run_id}/posts")
def posts(run_id: str, db: Db) -> list[dict[str, object]]:
    require_run(db, run_id)
    rows = db.scalars(
        select(Post).where(Post.run_id == run_id).order_by(Post.posted_at.desc(), Post.url)
    )
    return [post_view(row) for row in rows]


@router.get("/runs/{run_id}/commenters")
def commenters(
    run_id: str,
    db: Db,
    min_score: Annotated[float | None, Query(ge=0, le=100)] = None,
    persona: PersonaLabel | None = None,
    limit: Annotated[int | None, Query(gt=0)] = None,
) -> list[dict[str, object]]:
    require_run(db, run_id)
    stmt = select(Commenter).where(Commenter.run_id == run_id, Commenter.rank.is_not(None))
    if min_score is not None:
        stmt = stmt.where(Commenter.total_score >= min_score)
    if persona is not None:
        stmt = stmt.where(Commenter.persona_label == persona)
    people = [commenter_view(row) for row in db.scalars(stmt.order_by(Commenter.rank).limit(limit))]
    by_id = {person["id"]: person for person in people}
    links: dict[object, dict[str, dict[str, object]]] = {key: {} for key in by_id}
    excerpts: dict[tuple[str, str], list[dict[str, object]]] = {}
    if by_id:
        records = db.execute(
            select(PostCommentLink, Post)
            .join(Post, Post.id == PostCommentLink.post_id)
            .where(PostCommentLink.run_id == run_id, PostCommentLink.commenter_id.in_(by_id))
            .order_by(
                Post.posted_at.desc(), Post.url, PostCommentLink.commented_at, PostCommentLink.id
            )
        )
        for link, post in records:
            comments = excerpts.setdefault((link.commenter_id, post.id), [])
            if not comments:
                links[link.commenter_id][post.id] = {**post_view(post), "comments": comments}
            comments.append(
                {
                    "link_id": link.id,
                    "comment_excerpt": link.comment_excerpt,
                    "commented_at": iso_utc(link.commented_at),
                }
            )
    return [{**person, "posts": list(links[person["id"]].values())} for person in people]


def _download(run_id: str, db: Session, format_: ExportFormat) -> Response:
    try:
        snapshot = load_snapshot(db, run_id)
    except RunNotFound as error:
        raise HTTPException(404, str(error)) from None
    except ExportError as error:
        raise HTTPException(409, str(error)) from None
    return Response(
        snapshot.render(format_),
        media_type="text/csv" if format_ == "csv" else "application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{snapshot.filename(format_)}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/runs/{run_id}/export.csv")
def export_csv(run_id: str, db: Db) -> Response:
    return _download(run_id, db, "csv")


@router.get("/runs/{run_id}/export.json")
def export_json(run_id: str, db: Db) -> Response:
    return _download(run_id, db, "json")


@router.get("/runs/{run_id}/export")
def export_run(run_id: str, db: Db, format: ExportFormat) -> Response:
    return _download(run_id, db, format)


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: str, db: Db) -> Response:
    require_run(db, run_id)
    if not purge_runs(db, run_id=run_id):
        raise HTTPException(409, "Active runs cannot be purged.")
    return Response(status_code=204)


@router.post("/purge")
def purge(db: Db, request: PurgeRequest | None = None) -> dict[str, int]:
    days = request.older_than_days if request else get_settings().retention_days
    return {"deleted": purge_runs(db, older_than_days=days)}

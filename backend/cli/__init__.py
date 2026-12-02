from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.audit import audit_checks
from app.config import get_settings
from app.db.models import Commenter, Run
from app.db.runs import list_runs as stored_runs
from app.db.runs import purge_runs
from app.db.session import get_session_factory
from app.pipeline.analysis import METHOD_WARNING_PREFIX
from app.pipeline.export import ExportError, ExportFormat, load_snapshot
from app.pipeline.orchestrator import PipelineError, run_pipeline
from app.pipeline.runner import DEFAULT_PHRASE, normalize_phrase
from app.providers.base import ProviderDataError
from app.providers.registry import get_provider
from app.providers.supplied_provider import SuppliedProvider
from app.schemas.provider import DATA_SOURCE_LABELS

app = typer.Typer(
    help="EDXSO discovery tools", no_args_is_help=True, pretty_exceptions_show_locals=False
)


class Mode(StrEnum):
    TEST = "test"
    SUPPLIED = "supplied"
    API = "api"


class Format(StrEnum):
    CSV = "csv"
    JSON = "json"
    BOTH = "both"


def fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _export(
    session: Session, run_id: str, format_: Format, out: Path, *, csv_bom: bool = False
) -> None:
    formats: tuple[ExportFormat, ...]
    match format_:
        case Format.CSV:
            formats = ("csv",)
        case Format.JSON:
            formats = ("json",)
        case _:
            formats = ("csv", "json")
    try:
        snapshot = load_snapshot(session, run_id)
        files = {
            out / snapshot.filename(kind): snapshot.encode(kind, csv_bom=csv_bom)
            for kind in formats
        }
        out.mkdir(parents=True, exist_ok=True)
        for path, data in files.items():
            if path.exists() and path.read_bytes() != data:
                raise ExportError(
                    "A different export already exists; choose another output directory."
                )
        for path, data in files.items():
            if not path.exists():
                with path.open("xb") as file:
                    file.write(data)
            typer.echo(f"Wrote {path}")
    except ExportError as error:
        raise fail(str(error)) from None
    except OSError:
        raise fail("Could not write the export files.") from None
    except SQLAlchemyError:
        raise fail("Database unavailable; run python -m alembic upgrade head first.") from None


@app.command()
def run(
    phrase: Annotated[
        str | None, typer.Option(help=f"Search phrase (default: {DEFAULT_PHRASE}).")
    ] = None,
    mode: Annotated[Mode | None, typer.Option(help="Data source (default: test).")] = None,
    posts: Annotated[int | None, typer.Option(min=1)] = None,
    supplied_file: Annotated[Path | None, typer.Option()] = None,
    top: Annotated[int, typer.Option(min=1)] = 25,
    export_dir: Annotated[Path | None, typer.Option()] = None,
    csv_bom: Annotated[bool, typer.Option(help="Add a UTF-8 BOM to CSV exports.")] = False,
    resume: Annotated[
        str | None, typer.Option(help="Retry review rows in a ranked run ID.")
    ] = None,
) -> None:
    """Discover, analyze, and rank commenters."""
    if resume is not None and any(
        value is not None for value in (phrase, mode, posts, supplied_file)
    ):
        raise typer.BadParameter("Uses the stored phrase, mode, and posts.", param_hint="--resume")
    try:
        with get_session_factory()() as session:
            if resume is not None:
                result = run_pipeline(session, run_id=resume, resume=True)
            else:
                try:
                    phrase = normalize_phrase(DEFAULT_PHRASE if phrase is None else phrase)
                except ValueError as error:
                    raise typer.BadParameter(str(error), param_hint="--phrase") from None
                if supplied_file is not None and mode != Mode.SUPPLIED:
                    raise typer.BadParameter(
                        "Requires --mode supplied.", param_hint="--supplied-file"
                    )
                provider = (
                    SuppliedProvider(supplied_file)
                    if supplied_file is not None
                    else get_provider(mode or Mode.TEST)
                )
                if not provider.is_configured():
                    raise fail("Provider is not configured; check .env or provide a supplied file.")
                result = run_pipeline(
                    session,
                    phrase=phrase,
                    provider=provider,
                    posts_per_run=posts,
                    supplied_input="explicit_file"
                    if supplied_file is not None
                    else "configured_file",
                )
            summary = result.ingestion
            row = session.get(Run, summary.run_id)
            if result.needs_review:
                typer.echo(
                    f"Warning: {result.needs_review} classification(s) need review.", err=True
                )
            typer.echo(f"DATA_SOURCE: {row.data_source}  run_id={row.id}")
            typer.echo(DATA_SOURCE_LABELS.get(row.data_source, "Source not recorded"))
            typer.echo(
                f"Posts: {summary.counts.posts}  Commenters: {summary.counts.commenters}  "
                f"Links: {summary.counts.links}  Review: {result.needs_review}  "
                f"Model calls: {result.model_calls}"
            )
            if summary.no_match_message:
                typer.echo(summary.no_match_message)
                if export_dir is not None:
                    typer.echo("No ranked exports written.")
                return
            if method := row.config_json.get("analysis_method"):
                typer.echo(f"Analysis method: {method}")
            for warning in summary.warnings:
                if warning.startswith(METHOD_WARNING_PREFIX):
                    typer.echo(warning, err=True)
            typer.echo(
                "Token counts: "
                + " ".join(f"{key}={count}" for key, count in result.token_usage.items())
            )
            people = session.scalars(
                select(Commenter)
                .where(Commenter.run_id == row.id)
                .order_by(Commenter.rank)
                .limit(top)
            )
            for person in people:
                typer.echo(
                    f"{person.rank}. {person.display_name} | {person.persona_label} | "
                    f"{person.total_score:.2f}"
                )
            if export_dir is not None:
                _export(session, row.id, Format.BOTH, export_dir, csv_bom=csv_bom)
    except PipelineError as error:
        raise fail(str(error)) from None
    except ProviderDataError:
        raise fail("Invalid provider configuration.") from None
    except SQLAlchemyError:
        raise fail("Database unavailable; run python -m alembic upgrade head first.") from None


@app.command()
def export(
    run_id: Annotated[str, typer.Option()],
    format_: Annotated[Format, typer.Option("--format")] = Format.BOTH,
    out: Annotated[Path, typer.Option()] = Path("exports"),
    csv_bom: Annotated[bool, typer.Option(help="Add a UTF-8 BOM to CSV exports.")] = False,
) -> None:
    """Export a ranked run."""
    with get_session_factory()() as session:
        _export(session, run_id, format_, out, csv_bom=csv_bom)


@app.command("list-runs")
def list_runs() -> None:
    """List runs, statuses, and source labels."""
    with get_session_factory()() as session:
        typer.echo("RUN ID | STATUS | DATA_SOURCE | SOURCE LABEL")
        for row in stored_runs(session):
            label = DATA_SOURCE_LABELS.get(row.data_source, "Source not recorded")
            typer.echo(f"{row.id} | {row.status} | {row.data_source} | {label}")


@app.command()
def purge(
    run_id: Annotated[str | None, typer.Option()] = None,
    older_than_days: Annotated[int | None, typer.Option(min=1)] = None,
) -> None:
    """Delete a run or apply a retention age (defaults to RETENTION_DAYS)."""
    if run_id is not None and older_than_days is not None:
        raise typer.BadParameter("Choose --run-id or --older-than-days, not both.")
    with get_session_factory()() as session:
        deleted = purge_runs(
            session,
            run_id=run_id,
            older_than_days=older_than_days
            if run_id is not None
            else older_than_days or get_settings().retention_days,
        )
        typer.echo(f"Deleted runs: {deleted}")


@app.command()
def audit() -> None:
    """Check the repository and database without making network requests."""
    with get_session_factory()() as session:
        checks = audit_checks(session)
    typer.echo("RESULT | CHECK | LOCATION")
    for check in checks:
        status = "BLOCKER" if not check.passed else "WARNING" if check.warning else "OK"
        typer.echo(f"{status} | {check.name} | {check.location}")
    if not all(check.passed for check in checks):
        raise typer.Exit(code=1)

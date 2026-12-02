import re
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import LABELED_TEST_DATASET, Run, new_id, utc_now
from app.pipeline.discovery import discover_posts, persist_posts
from app.pipeline.extraction import extract_comments
from app.providers.base import (
    DataProvider,
    ProviderDataError,
    ProviderNotConfigured,
    contains_contacts,
)
from app.providers.registry import get_provider

DEFAULT_PHRASE = "K12 B2B Sales"
MAX_PHRASE_LENGTH = 120
STAGES = ("phrase_input", "post_discovery", "commenter_extraction")
SOURCE_BY_MODE = {"test": LABELED_TEST_DATASET, "api": "API", "supplied": "SUPPLIED"}
NO_MATCH_MESSAGE = "No posts in this dataset match this phrase. Use Supplied URLs or Live API mode."
_KEYCAP_EMOJI = re.compile(r"[0-9#*]\ufe0f?\u20e3")


@dataclass(frozen=True, slots=True)
class RunCounts:
    posts: int
    raw_comments: int
    commenters: int
    links: int
    merged_groups: int
    weak_identities: int


@dataclass(frozen=True, slots=True)
class RunSummary:
    run_id: str
    counts: RunCounts
    warnings: list[str]
    no_match_message: str | None = None


def normalize_phrase(phrase: str) -> str:
    """Collapse whitespace and validate the search phrase for every entry point."""
    normalized = " ".join(phrase.split())
    if not normalized:
        raise ValueError("Search phrase must not be empty.")
    if not 3 <= len(normalized) <= MAX_PHRASE_LENGTH:
        raise ValueError(f"Search phrase must have 3-{MAX_PHRASE_LENGTH} characters.")
    # Keycap emoji contain digit code points but do not make an emoji-only phrase valid.
    text = _KEYCAP_EMOJI.sub("", normalized)
    if sum(char.isalpha() or char.isdecimal() for char in text) < 2:
        raise ValueError("Search phrase must contain at least two letters or digits.")
    if contains_contacts(normalized):
        raise ValueError("Search phrase must not include contact information.")
    return normalized


def _failure_warning(stage: int, error: Exception) -> str:
    # Never persist exception bodies from providers or SQL: they can include raw payloads.
    match error:
        case ProviderNotConfigured():
            reason = "Provider is not configured."
        case ProviderDataError():
            reason = "Invalid provider data or traceability violation."
        case SQLAlchemyError():
            reason = "Database write or integrity error."
        case _:
            reason = f"Unexpected {type(error).__name__}."
    return f"Stage {stage} ({STAGES[stage - 1]}) failed: {reason}"


def run_stages_1_to_3(
    session: Session,
    phrase: str | None = None,
    provider: DataProvider | None = None,
    *,
    run_id: str | None = None,
    posts_per_run: int | None = None,
    commit: bool = True,
    progress: Callable[[int, dict[str, str]], None] | None = None,
) -> RunSummary:
    """Run ingestion in one transaction; use a dedicated session without unrelated writes."""
    previous = session.get(Run, run_id) if run_id is not None else None
    if run_id is not None and previous is None:
        raise ValueError("Cannot rerun an unknown run ID.")
    if previous is not None and phrase is None:
        # An upload or queued job uses the phrase accepted when its run was created.
        search_phrase = previous.phrase
    else:
        search_phrase = normalize_phrase(DEFAULT_PHRASE if phrase is None else phrase)
    if provider is None:
        provider = get_provider(previous.mode if previous else None)
    mode = provider.name
    if mode not in SOURCE_BY_MODE:
        raise ValueError("Provider name must be api, supplied, or test.")
    source = SOURCE_BY_MODE[mode]
    if previous is not None and (previous.mode, previous.phrase) != (mode, search_phrase):
        raise ValueError("A rerun must use the same phrase and provider mode.")
    settings_limit = get_settings().posts_per_run
    limit = (
        posts_per_run
        if posts_per_run is not None
        else int(
            previous.config_json.get("posts_per_run", settings_limit)
            if previous
            else settings_limit
        )
    )
    if limit < 1:
        raise ValueError("Post limit must be at least 1.")

    current_id = previous.id if previous is not None else new_id()
    created_at = previous.created_at if previous is not None else utc_now()
    run = (
        previous
        if previous is not None
        else Run(
            id=current_id,
            phrase=search_phrase,
            mode=mode,
            data_source=source,
            created_at=created_at,
        )
    )
    statuses = dict.fromkeys(STAGES, "pending")
    warnings: list[str] = []
    stage = 1

    def set_stage(status: str) -> None:
        statuses[STAGES[stage - 1]] = status
        run.stage = stage
        run.stage_statuses = statuses.copy()
        if progress is not None:
            progress(stage, statuses.copy())

    try:
        run.status = "running"
        run.finished_at = None
        run.warnings_json = []
        run.config_json = {**(run.config_json or {}), "posts_per_run": limit}
        run.config_json.pop("no_match_message", None)
        run.config_json.pop("extracted_commenters", None)
        for key in ("analysis_method", "analysis_methods", "analysis_mode", "analysis_quality"):
            run.config_json.pop(key, None)
        set_stage("running")
        session.add(run)
        session.flush()
        set_stage("completed")

        stage = 2
        set_stage("running")
        records, result = discover_posts(search_phrase, provider, limit)
        if result.data_source != source:
            raise ProviderDataError("Post data source does not match the provider mode.")
        run.data_source = result.data_source
        warnings.extend(result.warnings)
        if len(records) < limit:
            warnings.append(f"Requested {limit} posts; only {len(records)} are available.")
        no_match_message = None
        if not any(record.phrase_match != "none" for record in records.values()):
            no_match_message = NO_MATCH_MESSAGE
            warnings.append(no_match_message)
        posts = persist_posts(session, run.id, records)
        set_stage("completed")

        stage = 3
        set_stage("running")
        extraction = extract_comments(session, run, provider, records, posts)
        warnings.extend(extraction.warnings)
        warnings = list(dict.fromkeys(warnings))
        set_stage("completed")
        run.status = "completed"
        run.finished_at = utc_now()
        run.warnings_json = warnings
        if no_match_message:
            run.config_json = {
                **run.config_json,
                "no_match_message": no_match_message,
                "extracted_commenters": extraction.commenters,
            }
        summary = RunSummary(
            current_id,
            RunCounts(
                posts=len(posts),
                raw_comments=extraction.raw_comments,
                commenters=extraction.commenters,
                links=extraction.links,
                merged_groups=extraction.merged_groups,
                weak_identities=extraction.weak_identities,
            ),
            warnings,
            no_match_message,
        )
        if commit:
            session.commit()
        else:
            session.flush()
    except Exception as error:
        if not commit:
            raise
        session.rollback()
        run = session.get(Run, current_id) or Run(
            id=current_id,
            phrase=search_phrase,
            mode=mode,
            data_source=source,
            created_at=created_at,
        )
        set_stage("failed")
        run.status = "failed"
        run.finished_at = utc_now()
        run.warnings_json = list(dict.fromkeys([*warnings, _failure_warning(stage, error)]))
        session.add(run)
        session.commit()
        raise
    return summary

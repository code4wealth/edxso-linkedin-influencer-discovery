from datetime import UTC, datetime

from app.db.models import Commenter, Post, Run
from app.pipeline.orchestrator import progress_for
from app.pipeline.runner import NO_MATCH_MESSAGE
from app.schemas.provider import DATA_SOURCE_LABELS


def iso_utc(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat() if value is not None else None


def run_view(run: Run) -> dict[str, object]:
    stage, statuses = progress_for(run)
    config, warnings = run.config_json, run.warnings_json
    no_match_message = config.get("no_match_message")
    requested = config.get("posts_per_run")
    empty_discovery_warning = f"Requested {requested} posts; only 0 are available."
    if run.status == "completed" and (no_match_message or empty_discovery_warning in warnings):
        # Older runs recorded either mode-specific text or only the zero-post warning.
        warnings = [warning for warning in warnings if warning != no_match_message]
        warnings.append(NO_MATCH_MESSAGE)
        config = {**config, "no_match_message": NO_MATCH_MESSAGE}
        if stage == 3:
            statuses = {**statuses, "analysis": "skipped", "ranking": "skipped"}
    return {
        "id": run.id,
        "run_id": run.id,
        "phrase": run.phrase,
        "data_source": run.data_source,
        "data_source_label": DATA_SOURCE_LABELS.get(run.data_source, "Source not recorded"),
        "mode": run.mode,
        "status": run.status,
        "analysis_quality": run.config_json.get("analysis_quality", "unknown"),
        "analysis_method": config.get("analysis_method"),
        "analysis_methods": config.get("analysis_methods", []),
        "no_match_message": config.get("no_match_message"),
        "stage": stage,
        "stage_statuses": statuses,
        "warnings": warnings,
        "config": config,
        "created_at": iso_utc(run.created_at),
        "finished_at": iso_utc(run.finished_at),
    }


def post_view(post: Post) -> dict[str, object]:
    reported = post.comment_count_reported
    retrieved = post.comments_retrieved
    if reported is None or post.comment_retrieval_unverified:
        completeness = "completeness unverified"
    elif retrieved < reported:
        completeness = "fewer than reported"
    elif retrieved > reported:
        completeness = "more than reported"
    else:
        completeness = "matches reported count"
    return {
        "id": post.id,
        "url": post.url,
        "author_name": post.author_name,
        "author_headline": post.author_headline,
        "posted_at": iso_utc(post.posted_at),
        "snippet": post.snippet,
        "phrase_match": post.phrase_match,
        "comments_retrieved": retrieved,
        "comment_count_reported": reported,
        "expected_comment_count": reported,
        "comment_completeness": completeness,
    }


def commenter_view(person: Commenter) -> dict[str, object]:
    unclassified_review = person.needs_review and not person.has_rule_classification
    return {
        "id": person.id,
        "display_name": person.display_name,
        "profile_url": person.profile_url,
        "profile_link_missing": not person.profile_url,
        "headline": person.headline,
        "role": person.role,
        "organization": person.organization,
        "location": person.location,
        "persona_label": "unclassified" if unclassified_review else person.persona_label,
        "evidence_level": person.signals_json.get("evidence_level"),
        "weak_identity": person.weak_identity,
        "needs_review": person.needs_review,
        "analysis_method": person.analysis_method,
        "provisional": person.needs_review or person.analysis_method not in (None, "llm+embedding"),
        "analysis_status": (
            "rule_based"
            if person.has_rule_classification
            else "unclassified"
            if unclassified_review
            else "classified"
            if person.persona_label
            else "pending"
        ),
        "is_test_record": person.is_test_record,
        "rank": person.rank,
        "persona_fit": person.persona_fit,
        "multi_school_reach": person.multi_school_reach,
        "engagement_depth": person.engagement_depth,
        "total_score": person.total_score,
        "explanation": person.explanation,
        "signals": person.signals_json,
        "evidence": person.evidence_json,
    }

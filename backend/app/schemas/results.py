from datetime import UTC, datetime

from app.db.models import Commenter, Post, Run
from app.pipeline.orchestrator import progress_for


def iso_utc(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat() if value is not None else None


def run_view(run: Run) -> dict[str, object]:
    stage, statuses = progress_for(run)
    return {
        "id": run.id,
        "run_id": run.id,
        "phrase": run.phrase,
        "data_source": run.data_source,
        "mode": run.mode,
        "status": run.status,
        "analysis_quality": run.config_json.get("analysis_quality", "unknown"),
        "stage": stage,
        "stage_statuses": statuses,
        "warnings": run.warnings_json,
        "config": run.config_json,
        "created_at": iso_utc(run.created_at),
        "finished_at": iso_utc(run.finished_at),
    }


def post_view(post: Post) -> dict[str, object]:
    return {
        "id": post.id,
        "url": post.url,
        "author_name": post.author_name,
        "author_headline": post.author_headline,
        "posted_at": iso_utc(post.posted_at),
        "snippet": post.snippet,
        "phrase_match": post.phrase_match,
        "comments_retrieved": post.comments_retrieved,
        "comment_count_reported": post.comment_count_reported,
        "expected_comment_count": post.comment_count_reported,
    }


def commenter_view(person: Commenter) -> dict[str, object]:
    return {
        "id": person.id,
        "display_name": person.display_name,
        "profile_url": person.profile_url,
        "headline": person.headline,
        "role": person.role,
        "organization": person.organization,
        "location": person.location,
        "persona_label": "unclassified" if person.needs_review else person.persona_label,
        "weak_identity": person.weak_identity,
        "needs_review": person.needs_review,
        "analysis_status": (
            "unclassified"
            if person.needs_review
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

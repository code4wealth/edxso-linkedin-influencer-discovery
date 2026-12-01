from collections import defaultdict
from itertools import batched

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Commenter, Post, PostCommentLink, Run
from app.llm.client import LlmClient, content_hash
from app.llm.embeddings import match_anchors
from app.llm.prompts import AnalysisInput
from app.providers.base import sanitize_comment_fields
from app.schemas.analysis import CommenterAnalysis

REVIEW_WARNING_PREFIX = "Classification needs review: "
_EMBEDDING_SIGNALS = ("non_school_cosine", "contrastive_margin", "contrastive_similarity")


def run_commenters(session: Session, run_id: str) -> tuple[Run, list[Commenter]]:
    run = session.get(Run, run_id)
    if run is None or run.status != "completed" or run.stage < 3:
        raise ValueError("A completed ingestion run is required.")
    people = list(
        session.scalars(
            select(Commenter).where(Commenter.run_id == run_id).order_by(Commenter.identity_key)
        )
    )
    return run, people


def _safe_text(text: str | None) -> str:
    clean, _ = sanitize_comment_fields({"headline": text})
    value = clean["headline"]
    return value if isinstance(value, str) else ""


def analysis_inputs(
    session: Session, run_id: str, people: list[Commenter]
) -> dict[str, AnalysisInput]:
    excerpts: dict[str, list[str]] = defaultdict(list)
    snippets: dict[str, dict[str, None]] = defaultdict(dict)
    rows = session.execute(
        select(PostCommentLink.commenter_id, PostCommentLink.comment_excerpt, Post.snippet)
        .join(Post, (Post.id == PostCommentLink.post_id) & (Post.run_id == PostCommentLink.run_id))
        .where(PostCommentLink.run_id == run_id)
        .order_by(Post.url, PostCommentLink.commented_at, PostCommentLink.comment_hash)
    )
    for identifier, excerpt, snippet in rows:
        excerpts[identifier].append(_safe_text(excerpt))
        snippets[identifier][_safe_text(snippet)] = None
    return {
        row.id: AnalysisInput(
            _safe_text(row.headline), tuple(excerpts[row.id]), tuple(snippets[row.id])
        )
        for row in people
    }


def _persist(row: Commenter, result: CommenterAnalysis | None) -> None:
    # A completed analysis invalidates downstream ranks, even when served from cache.
    row.persona_fit = row.multi_school_reach = row.engagement_depth = row.total_score = None
    row.rank = row.explanation = None
    row.needs_review = result is None
    row.role = result.role if result else None
    row.organization = result.organization if result else None
    row.location = result.location if result else None
    row.persona_label = result.persona_label if result else "unclassified"
    row.llm_persona_score = result.llm_persona_score if result else None
    row.role_confidence = result.role_confidence if result else 0.0
    row.multi_school_level = result.multi_school_level if result else None
    row.comment_substance = result.comment_substance if result else None
    row.signals_json = (
        {"school_ecosystem_signals": result.school_ecosystem_signals} if result else {}
    )
    if result and result.non_match_reason:
        row.signals_json = {**row.signals_json, "non_match_reason": result.non_match_reason}
    row.evidence_json = (
        {"evidence": [entry.model_dump() for entry in result.evidence]} if result else {}
    )
    row.uncertainty_notes = result.uncertainty_notes if result else "Classification unavailable."


def analyze_run(
    session: Session,
    run_id: str,
    client: LlmClient | None = None,
    *,
    resume: bool = False,
    commit: bool = True,
) -> int:
    """Persist analysis and its run-scoped cache; return the number needing review."""
    run, people = run_commenters(session, run_id)
    pending = [row for row in people if row.needs_review] if resume else people
    if client is None:
        client = LlmClient(session, run_id)
    if client.run_id != run_id or client.session is not session:
        raise ValueError("Analysis client must use the same run and session.")
    try:
        review_count = 0
        if pending:
            client.ensure_ready(include_embeddings=not resume)
            inputs = analysis_inputs(session, run_id, pending)
            matches = {}
            if not resume:
                profiles = {
                    key: profile
                    for key, item in inputs.items()
                    if (profile := item.embedding_text())
                }
                matches = match_anchors(client, profiles)
            for chunk in batched(pending, min(5, client.settings.llm_batch_size)):
                results = client.classify(
                    {row.id: inputs[row.id] for row in chunk}, retry_review=resume
                )
                for row in chunk:
                    embedding = {
                        key: row.signals_json[key]
                        for key in _EMBEDDING_SIGNALS
                        if resume and key in row.signals_json
                    }
                    if not resume:
                        match = matches.get(row.id)
                        row.best_anchor = match.label if match else None
                        row.embedding_similarity = match.persona_cosine if match else None
                        if match:
                            embedding = {
                                "non_school_cosine": match.non_school_cosine,
                                "contrastive_margin": match.margin,
                                "contrastive_similarity": match.similarity,
                            }
                    row.input_hash = content_hash(inputs[row.id].text())
                    _persist(row, results[row.id])
                    row.signals_json = {**row.signals_json, **embedding}
                    review_count += row.needs_review
                session.flush()
        statuses = {**run.stage_statuses, "analysis": "completed"}
        statuses.pop("ranking", None)
        run.stage = 4
        run.stage_statuses = statuses
        run.config_json = {
            **run.config_json,
            "analysis_quality": (
                "full"
                if not review_count
                else "partial"
                if review_count < len(people)
                else "degraded"
            ),
        }
        warnings = [w for w in run.warnings_json if not w.startswith(REVIEW_WARNING_PREFIX)]
        if review_count:
            warnings.append(
                f"{REVIEW_WARNING_PREFIX}{review_count} commenter(s); "
                "chat did not return a usable classification. "
                "Affected scores are provisional: embeddings and observed engagement only."
            )
        run.warnings_json = warnings
        if commit:
            session.commit()
        else:
            session.flush()
        return review_count
    except Exception:
        if commit:
            session.rollback()
        raise

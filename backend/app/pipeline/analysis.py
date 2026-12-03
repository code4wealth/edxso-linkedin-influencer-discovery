from collections import Counter, defaultdict
from itertools import batched

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Commenter, Post, PostCommentLink, Run
from app.llm.client import LlmClient, LlmClientError, content_hash
from app.llm.embeddings import AnchorMatch, match_anchors, match_local_anchors
from app.llm.prompts import AnalysisInput
from app.llm.rules import RuleAnalysis, classify_with_rules
from app.providers.base import sanitize_comment_fields
from app.schemas.analysis import CommenterAnalysis
from app.schemas.provider import PROFILE_FACT_FIELDS

REVIEW_WARNING_PREFIX = "Classification needs review: "
METHOD_WARNING_PREFIX = "Analysis quality reduced: "
_EMBEDDING_SIGNALS = (
    "non_school_cosine",
    "contrastive_margin",
    "contrastive_similarity",
    "local_similarity",
)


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


def _persist(row: Commenter, result: CommenterAnalysis) -> None:
    # A completed analysis invalidates downstream ranks, even when served from cache.
    row.persona_fit = row.multi_school_reach = row.engagement_depth = row.total_score = None
    row.rank = row.explanation = None
    facts = row.profile_facts_json or {}
    for field in PROFILE_FACT_FIELDS:
        setattr(row, field, facts.get(field, getattr(result, field)))
    row.persona_label = result.persona_label
    row.llm_persona_score = result.llm_persona_score
    row.role_confidence = result.role_confidence
    row.multi_school_level = result.multi_school_level
    row.comment_substance = result.comment_substance
    if isinstance(result, RuleAnalysis):
        level = result.evidence_level
    elif result.persona_label != "other":
        level = "supported"
    elif result.non_match_reason == "unrelated_work":
        level = "clear_non_match"
    else:
        level = "insufficient_evidence"
    row.signals_json = {
        "school_ecosystem_signals": result.school_ecosystem_signals,
        "evidence_level": level,
    }
    if result.non_match_reason:
        row.signals_json = {**row.signals_json, "non_match_reason": result.non_match_reason}
    row.evidence_json = {"evidence": [entry.model_dump() for entry in result.evidence]}
    row.uncertainty_notes = result.uncertainty_notes


def _similarity(
    client: LlmClient, inputs: dict[str, AnalysisInput]
) -> tuple[str, dict[str, AnchorMatch]]:
    texts = {key: text for key, item in inputs.items() if (text := item.embedding_text())}
    if texts and client.embeddings_configured:
        deadline = client.deadline
        try:
            if deadline is not None and client.chat_configured:
                remaining = max(0, deadline - client.clock())
                client.deadline = deadline - min(30, remaining / 2)
            return "embedding", match_anchors(client, texts)
        except LlmClientError:
            pass  # Use the same similarity scale and representation for the whole run.
        finally:
            client.deadline = deadline
    return "local", match_local_anchors(texts)


def _record_methods(run: Run, people: list[Commenter], review_count: int) -> None:
    counts = Counter(row.analysis_method for row in people if row.analysis_method)
    methods = sorted(counts)
    method = methods[0] if len(methods) == 1 and sum(counts.values()) == len(people) else None
    reduced = any(value != "llm+embedding" for value in methods)
    quality = "full" if methods else run.config_json.get("analysis_quality", "unknown")
    if review_count and not reduced:
        quality = "partial" if review_count < len(people) else "degraded"  # Legacy rows.
    run.config_json = {
        **run.config_json,
        "analysis_method": "mixed" if len(methods) > 1 else method,
        "analysis_methods": methods,
        "analysis_quality": "reduced" if reduced else quality,
    }
    warnings = [
        warning
        for warning in run.warnings_json
        if not warning.startswith((REVIEW_WARNING_PREFIX, METHOD_WARNING_PREFIX))
    ]
    if reduced:
        detail = ", ".join(f"{value} ({counts[value]})" for value in methods)
        warnings.append(f"{METHOD_WARNING_PREFIX}{detail}. Fallback scores are provisional.")
    if review_count:
        warnings.append(
            f"{REVIEW_WARNING_PREFIX}{review_count} commenter(s); "
            "chat did not return a usable classification."
        )
    run.warnings_json = warnings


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
    if client is None:
        client = LlmClient(session, run_id)
    if client.run_id != run_id or client.session is not session:
        raise ValueError("Analysis client must use the same run and session.")
    local_only = client.settings.analysis_mode == "local_only"
    pending = [row for row in people if row.needs_review and not local_only] if resume else people
    try:
        if pending:
            inputs = analysis_inputs(session, run_id, pending)
            similarity, matches = ("embedding", {}) if resume else _similarity(client, inputs)
            chat_ready = client.chat_configured
            for chunk in batched(pending, min(5, client.settings.llm_batch_size)):
                results = {}
                if chat_ready:
                    try:
                        results = client.classify(
                            {row.id: inputs[row.id] for row in chunk}, retry_review=resume
                        )
                    except LlmClientError:
                        chat_ready = False  # Invalid or missing service configuration.
                for row in chunk:
                    embedding = {
                        key: row.signals_json[key]
                        for key in _EMBEDDING_SIGNALS
                        if resume and key in row.signals_json
                    }
                    if not resume:
                        match = matches.get(row.id)
                        row.best_anchor = match.label if match else None
                        row.embedding_similarity = (
                            match.persona_cosine if match and similarity == "embedding" else None
                        )
                        if match:
                            embedding = {
                                "non_school_cosine": match.non_school_cosine,
                                "contrastive_margin": match.margin,
                                "contrastive_similarity": match.similarity,
                            }
                        if similarity == "local":
                            embedding["local_similarity"] = match.local_similarity if match else 0.0
                    item = inputs[row.id]
                    classification = results.get(row.id)
                    classification_method = "llm" if classification is not None else "rules"
                    row_similarity = similarity
                    if resume and row.analysis_method:
                        row_similarity = row.analysis_method.split("+")[1]
                    row.analysis_method = f"{classification_method}+{row_similarity}"
                    row.needs_review = classification is None and not local_only
                    row.input_hash = content_hash(item.text())
                    _persist(row, classification or classify_with_rules(item))
                    row.signals_json = {**row.signals_json, **embedding}
                session.flush()
        statuses = {**run.stage_statuses, "analysis": "completed"}
        statuses.pop("ranking", None)
        run.stage = 4
        run.stage_statuses = statuses
        if not resume:
            run.config_json = {
                **run.config_json,
                "analysis_mode": client.settings.analysis_mode,
                "scoring_version": 2,
            }
        review_count = sum(row.needs_review for row in people)
        _record_methods(run, people, review_count)
        if commit:
            session.commit()
        else:
            session.flush()
        return review_count
    except Exception:
        if commit:
            session.rollback()
        raise

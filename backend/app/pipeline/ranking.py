import re
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Commenter, Post, PostCommentLink
from app.llm.client import LlmClient, LlmClientError
from app.llm.embeddings import CONTRASTIVE_OFFSET, CONTRASTIVE_SPAN
from app.llm.prompts import AnalysisInput
from app.pipeline.analysis import analysis_inputs, run_commenters
from app.schemas.analysis import Evidence

REACH_WEIGHTS = (0.0, 0.4, 0.75, 1.0)
_NON_MATCH_DETAILS = {
    "unrelated_work": "describes work outside education, not a K–12 role",
    "general_participation": "shows participation, not responsibility for school decisions",
    "school_adjacent": "describes education-adjacent work, not a demonstrated target school role",
    "keywords_without_role": "uses topic keywords without identifying a school-ecosystem role",
}


@dataclass(frozen=True, slots=True)
class ScoreComponents:
    persona_fit: float
    multi_school_reach: float
    engagement_depth: float

    @property
    def total(self) -> float:
        return round(self.persona_fit + self.multi_school_reach + self.engagement_depth, 2)

    def strongest(self) -> tuple[str, float]:
        return max(
            (
                ("persona fit", self.persona_fit),
                ("multi-school reach", self.multi_school_reach),
                ("engagement depth", self.engagement_depth),
            ),
            key=lambda part: part[1],
        )


def calculate_scores(
    *,
    embedding_similarity: float,
    llm_persona_score: float,
    role_confidence: float,
    multi_school_level: int,
    distinct_posts: int,
    post_count: int,
    comment_substance: float,
    needs_review: bool = False,
) -> ScoreComponents:
    similarity = embedding_similarity  # Stored normalized contrastive margin.
    if needs_review:
        persona_fit, reach = 50 * 0.4 * similarity, 0.0
        comment_substance = 0.0
    else:
        persona_fit = 50 * (0.6 * llm_persona_score + 0.4 * similarity) * role_confidence
        reach = 30 * REACH_WEIGHTS[multi_school_level]
    repeat = (distinct_posts - 1) / (post_count - 1) if post_count > 1 else 0
    engagement = 20 * (0.6 * repeat + 0.4 * comment_substance)
    return ScoreComponents(persona_fit, reach, engagement)


def _excerpt(field: str, text: str) -> Evidence | None:
    prefix = re.match(r"\S+(?:\s+\S+){0,24}", text[:280].strip())
    return Evidence(field=field, quote=prefix[0]) if prefix else None


def _evidence_options(row: Commenter, item: AnalysisInput) -> list[Evidence]:
    options = []
    raw = row.evidence_json.get("evidence", [])
    for value in raw if isinstance(raw, list) else ():
        try:
            candidate = Evidence.model_validate(value)
        except ValidationError:
            continue
        sources = (item.headline,) if candidate.field == "headline" else item.comments
        if any(candidate.quote.casefold() in source.casefold() for source in sources):
            options.append(candidate)
    if options:
        return options
    if headline := _excerpt("headline", item.headline):
        return [headline]
    for comment in item.comments:
        if excerpt := _excerpt("comment", comment):
            return [excerpt]
    return []


def _explanation(
    row: Commenter,
    score: ScoreComponents,
    evidence: Evidence | None,
    headline: Evidence | None,
    distinct_posts: int,
    post_count: int,
) -> str:
    citation = (
        f"{evidence.field} evidence: “{evidence.quote}”" if evidence else "no usable text evidence"
    )
    if row.needs_review:
        return (
            "Classification was unavailable (needs review); the provisional score uses only "
            f"embeddings and repeat engagement ({citation}). "
            f"They commented on {distinct_posts} of {post_count} posts."
        )
    engagement = f"They commented on {distinct_posts} of {post_count} posts"
    if row.persona_label == "other":
        source = headline or evidence
        reason = row.signals_json.get("non_match_reason")
        detail = _NON_MATCH_DETAILS.get(reason) if headline and isinstance(reason, str) else None
        if source:
            label = "The headline" if headline else "The available comment excerpt"
            detail = (
                detail or "does not establish a school leadership, advisory, or purchasing role"
            )
            summary = f"{label} “{source.quote}” {detail}."
        else:
            summary = "No usable headline or comment establishes a school-ecosystem role."
        if score.multi_school_reach:
            context = f"with {score.multi_school_reach:g} points for multi-school reach"
        elif score.engagement_depth:
            context = f"with {score.engagement_depth:g} engagement points but no reach points"
        else:
            context = "with no points for engagement or multi-school reach"
        return f"{summary} {engagement}, {context}."
    details = [
        f"{label}: “{value}”"
        for label, value in (("role", row.role), ("organization", row.organization))
        if value and evidence and value.casefold() in evidence.quote.casefold()
    ]
    persona = (row.persona_label or "other").replace("_", " ")
    if details:
        persona += f" ({', '.join(details)})"
    component, points = score.strongest()
    headline_context = (
        f"; profile headline: “{headline.quote}”"
        if headline and (not evidence or evidence.field != "headline")
        else ""
    )
    reach_context = (
        "; the supplied text did not establish multi-school reach"
        if not row.multi_school_level
        else ""
    )
    return (
        f"Persona: {persona}; top score component: {component} ({points:.2f} points); "
        f"{citation}{headline_context}. {engagement}{reach_context}."
    )


def rank_run(
    session: Session,
    run_id: str,
    *,
    settings: Settings | None = None,
    client: LlmClient | None = None,
    commit: bool = True,
) -> list[Commenter]:
    """Rank a completed analysis in a dedicated session and persist the ranked snapshot."""
    settings = settings or (client.settings if client is not None else get_settings())
    try:
        run, people = run_commenters(session, run_id)
        if run.stage < 4:
            raise ValueError("Complete analysis before ranking.")
        post_count = (
            session.scalar(select(func.count()).select_from(Post).where(Post.run_id == run_id)) or 0
        )
        link_counts = session.execute(
            select(PostCommentLink.commenter_id, func.count(distinct(PostCommentLink.post_id)))
            .where(PostCommentLink.run_id == run_id)
            .group_by(PostCommentLink.commenter_id)
        )
        counts = {identifier: count for identifier, count in link_counts}
        inputs = analysis_inputs(session, run_id, people)
        explainer = (
            (client or LlmClient(session, run_id, settings=settings))
            if settings.explain_with_llm
            else None
        )
        if explainer and (explainer.run_id != run_id or explainer.session is not session):
            raise ValueError("Explanation client must use the same run and session.")

        for row in people:
            engaged = counts.get(row.id, 0)
            if not 1 <= engaged <= post_count:
                raise ValueError("Ranking requires a traceable post link for each commenter.")
            score = calculate_scores(
                embedding_similarity=row.signals_json.get("contrastive_similarity", 0.0),
                llm_persona_score=row.llm_persona_score or 0.0,
                role_confidence=row.role_confidence or 0.0,
                multi_school_level=row.multi_school_level or 0,
                distinct_posts=engaged,
                post_count=post_count,
                comment_substance=row.comment_substance or 0.0,
                needs_review=row.needs_review,
            )
            choices = _evidence_options(row, inputs[row.id])
            evidence = choices[0] if choices else None
            if explainer and choices and not row.needs_review:
                try:
                    evidence = (
                        explainer.select_evidence(
                            choices,
                            persona=row.persona_label or "other",
                            component=score.strongest()[0],
                        )
                        or evidence
                    )
                except LlmClientError:
                    # Optional prose must not prevent a ranked snapshot on service failure.
                    explainer = None

            row.persona_fit = score.persona_fit
            row.multi_school_reach = score.multi_school_reach
            row.engagement_depth = score.engagement_depth
            row.total_score = score.total
            row.explanation = _explanation(
                row,
                score,
                evidence,
                _excerpt("headline", inputs[row.id].headline),
                engaged,
                post_count,
            )

        people.sort(
            key=lambda row: (
                -(row.total_score or 0.0),
                -counts[row.id],
                row.display_name.casefold(),
                row.display_name,
                row.identity_key,
            )
        )
        for rank, row in enumerate(people, start=1):
            row.rank = rank
        run.config_json = {
            **run.config_json,
            "contrastive_offset": CONTRASTIVE_OFFSET,
            "contrastive_span": CONTRASTIVE_SPAN,
            "explain_with_llm": settings.explain_with_llm,
        }
        run.stage = 5
        run.stage_statuses = {**run.stage_statuses, "ranking": "completed"}
        if commit:
            session.commit()
        else:
            session.flush()
        return people
    except Exception:
        if commit:
            session.rollback()
        raise

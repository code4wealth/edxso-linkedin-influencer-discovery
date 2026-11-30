from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.config import DEFAULT_RANKING_SIM_HIGH, DEFAULT_RANKING_SIM_LOW, Settings, get_settings
from app.db.models import Commenter, Post, PostCommentLink
from app.llm.client import LlmClient, LlmClientError
from app.llm.prompts import AnalysisInput
from app.pipeline.analysis import analysis_inputs, run_commenters
from app.schemas.analysis import Evidence

REACH_WEIGHTS = (0.0, 0.4, 0.75, 1.0)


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


def normalize_similarity(
    cosine: float, low: float = DEFAULT_RANKING_SIM_LOW, high: float = DEFAULT_RANKING_SIM_HIGH
) -> float:
    if not -1 <= low < high <= 1:
        raise ValueError("Require -1 <= RANKING_SIM_LOW < RANKING_SIM_HIGH <= 1.")
    return max(0.0, min(1.0, (cosine - low) / (high - low)))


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
    low: float = DEFAULT_RANKING_SIM_LOW,
    high: float = DEFAULT_RANKING_SIM_HIGH,
) -> ScoreComponents:
    similarity = normalize_similarity(embedding_similarity, low, high)
    if needs_review:
        persona_fit, reach = 50 * similarity, 0.0
    else:
        persona_fit = 50 * (0.6 * llm_persona_score + 0.4 * similarity) * role_confidence
        reach = 30 * REACH_WEIGHTS[multi_school_level]
    repeat = (distinct_posts - 1) / (post_count - 1) if post_count > 1 else 0
    engagement = 20 * (0.6 * repeat + 0.4 * comment_substance)
    return ScoreComponents(persona_fit, reach, engagement)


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
    if item.headline:
        return [Evidence(field="headline", quote=" ".join(item.headline[:280].split()[:25]))]
    for excerpt in item.comments:
        if excerpt:
            return [Evidence(field="comment", quote=" ".join(excerpt.split()[:25]))]
    return []


def _explanation(
    row: Commenter,
    item: AnalysisInput,
    score: ScoreComponents,
    evidence: Evidence | None,
    distinct_posts: int,
    post_count: int,
) -> str:
    sources = (item.headline, *item.comments)
    details = [
        f"{label}: “{value}”"
        for label, value in (("role", row.role), ("organization", row.organization))
        if value and any(value.casefold() in source.casefold() for source in sources)
    ]
    persona = (row.persona_label or "other").replace("_", " ")
    if row.needs_review:
        persona += " (needs review)"
    if details:
        persona += f" ({', '.join(details)})"
    component, points = score.strongest()
    citation = (
        f"{evidence.field} evidence: “{evidence.quote}”" if evidence else "no usable text evidence"
    )
    return (
        f"Persona: {persona}; top score component: {component} ({points:.2f} points); {citation}. "
        f"They commented on {distinct_posts} of {post_count} posts."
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
                embedding_similarity=row.embedding_similarity or 0.0,
                llm_persona_score=row.llm_persona_score or 0.0,
                role_confidence=row.role_confidence or 0.0,
                multi_school_level=row.multi_school_level or 0,
                distinct_posts=engaged,
                post_count=post_count,
                comment_substance=row.comment_substance or 0.0,
                needs_review=row.needs_review,
                low=settings.ranking_sim_low,
                high=settings.ranking_sim_high,
            )
            choices = _evidence_options(row, inputs[row.id])
            evidence = choices[0] if choices else None
            if explainer and choices:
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
                row, inputs[row.id], score, evidence, engaged, post_count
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
            "ranking_sim_low": settings.ranking_sim_low,
            "ranking_sim_high": settings.ranking_sim_high,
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

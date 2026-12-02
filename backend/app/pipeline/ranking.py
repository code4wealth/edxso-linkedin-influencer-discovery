import re
from collections import defaultdict
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Commenter, Post, PostCommentLink
from app.llm.client import LlmClient, LlmClientError
from app.llm.embeddings import CONTRASTIVE_OFFSET, CONTRASTIVE_SPAN
from app.llm.prompts import AnalysisInput
from app.pipeline.analysis import analysis_inputs, run_commenters
from app.schemas.analysis import Evidence

REACH_WEIGHTS = (0.0, 0.4, 0.75, 1.0)
_COMMENT_WORD = re.compile(r"[^\W\d_]+")
_FILLER = frozenset(
    "about am an and are at be been but can could do for from had has have how in is it me "
    "my of on or our so that the their them there they this to up us was we were what when "
    "where which who will with would you your thanks thank please interested great good nice "
    "post share sharing hello hi yes agree congratulations appreciate helpful insightful "
    "informative much very really just redacted email phone".split()
)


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
    local_similarity: float | None = None,
    substantive_posts: int | None = None,
) -> ScoreComponents:
    similarity = embedding_similarity  # Stored normalized contrastive margin.
    if needs_review:
        persona_fit, reach = 50 * 0.4 * similarity, 0.0
        if substantive_posts is None:  # Historical reviews may only have model-derived substance.
            comment_substance = 0.0
    else:
        persona_fit = 50 * (0.6 * llm_persona_score + 0.4 * similarity) * role_confidence
        reach = 30 * REACH_WEIGHTS[multi_school_level]
    if local_similarity is not None:
        role_points = 0.0 if needs_review else 30 * llm_persona_score * role_confidence
        persona_fit = role_points + 20 * local_similarity
    eligible_posts = distinct_posts if substantive_posts is None else substantive_posts
    repeat = max(0, eligible_posts - 1) / (post_count - 1) if post_count > 1 else 0
    engagement = 20 * (0.6 * repeat + 0.4 * comment_substance)
    return ScoreComponents(persona_fit, reach, engagement)


def _comment_quality(excerpt: str, phrase_words: set[str]) -> float:
    words = set(_COMMENT_WORD.findall(excerpt.casefold())) - _FILLER - phrase_words
    informative = sum(len(word) >= 3 for word in words)
    return min(informative / 12, 1.0) if informative >= 5 else 0.0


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
    score: ScoreComponents,
    evidence: Evidence | None,
    distinct_posts: int,
    post_count: int,
    *,
    needs_review: bool,
    method: str | None,
    substantive_posts: int | None,
) -> str:
    citation = (
        f"{evidence.field} evidence: “{evidence.quote}”" if evidence else "no usable text evidence"
    )
    engagement = f"They commented on {distinct_posts} of {post_count} posts."
    if substantive_posts is not None:
        engagement = (
            f"They commented on {distinct_posts} of {post_count} posts; "
            f"{substantive_posts} met the excerpt substance threshold."
        )
    if needs_review:
        signals = (
            "similarity and engagement"
            if substantive_posts is not None
            else "embeddings and repeat engagement"
        )
        return (
            "Classification was unavailable (needs review); the provisional score uses only "
            f"{signals} ({citation}). {engagement}"
        )
    component, points = score.strongest()
    if method and method != "llm+embedding":
        return (
            f"Provisional {method} score — top component: {component} ({points:.2f} points); "
            f"{citation}. {engagement}"
        )
    return f"Top score component: {component} ({points:.2f} points); {citation}. {engagement}"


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
        use_excerpt_engagement = run.config_json.get("scoring_version") == 2
        phrase_words = set(_COMMENT_WORD.findall(run.phrase.casefold()))
        post_quality: dict[str, dict[str, float]] = defaultdict(dict)
        links = session.execute(
            select(
                PostCommentLink.commenter_id,
                PostCommentLink.post_id,
                PostCommentLink.comment_excerpt,
            ).where(PostCommentLink.run_id == run_id)
        )
        for identifier, post_id, excerpt in links:
            quality = (
                _comment_quality(excerpt or "", phrase_words) if use_excerpt_engagement else 0.0
            )
            post_quality[identifier][post_id] = max(
                post_quality[identifier].get(post_id, 0.0), quality
            )
        inputs = analysis_inputs(session, run_id, people)
        use_explainer = (
            settings.explain_with_llm
            and settings.analysis_mode == "auto"
            and run.config_json.get("analysis_mode") != "local_only"
        )
        explainer = (
            (client or LlmClient(session, run_id, settings=settings)) if use_explainer else None
        )
        if explainer and (explainer.run_id != run_id or explainer.session is not session):
            raise ValueError("Explanation client must use the same run and session.")

        for row in people:
            qualities = post_quality[row.id].values()
            engaged = len(qualities)
            if not 1 <= engaged <= post_count:
                raise ValueError("Ranking requires a traceable post link for each commenter.")
            unclassified_review = row.needs_review and not row.has_rule_classification
            substantive_posts = (
                sum(quality > 0 for quality in qualities) if use_excerpt_engagement else None
            )
            if use_excerpt_engagement:
                row.comment_substance = max(qualities)
            score = calculate_scores(
                embedding_similarity=row.signals_json.get("contrastive_similarity", 0.0),
                llm_persona_score=row.llm_persona_score or 0.0,
                role_confidence=row.role_confidence or 0.0,
                multi_school_level=row.multi_school_level or 0,
                distinct_posts=engaged,
                post_count=post_count,
                comment_substance=row.comment_substance or 0.0,
                needs_review=unclassified_review,
                local_similarity=row.signals_json.get("local_similarity"),
                substantive_posts=substantive_posts,
            )
            choices = _evidence_options(row, inputs[row.id])
            evidence = choices[0] if choices else None
            if explainer and choices and not row.needs_review and not row.has_rule_classification:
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
                score,
                evidence,
                engaged,
                post_count,
                needs_review=unclassified_review,
                method=row.analysis_method,
                substantive_posts=substantive_posts,
            )

        people.sort(
            key=lambda row: (
                -(row.total_score or 0.0),
                -len(post_quality[row.id]),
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
            "explain_with_llm": use_explainer,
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

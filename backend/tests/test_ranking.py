import csv
import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Commenter, Run
from app.llm.client import LlmClient
from app.llm.embeddings import CONTRASTIVE_OFFSET, CONTRASTIVE_SPAN, normalize_margin
from app.pipeline.analysis import analyze_run
from app.pipeline.export import load_snapshot
from app.pipeline.ranking import calculate_scores, rank_run
from app.pipeline.runner import run_stages_1_to_3
from app.providers.supplied_provider import SuppliedProvider
from app.providers.test_provider import TestProvider

pytestmark = pytest.mark.usefixtures("block_sockets")
PHRASE = "K12 B2B Sales"
FIRST = "https://example.invalid/post/1"
SECOND = "https://example.invalid/post/2"
SAMPLE_HEADLINE = "Campus Director at Fixture Network"
SAMPLE_EXCERPT = "I lead the enrollment team"


def test_local_ranking_grades_grounded_roles_similarity_and_engagement(
    db: Session, tmp_path: Path
) -> None:
    third = "https://example.invalid/post/3"
    detail = "We piloted weekly intake surveys before redesigning the application queue."
    followup = "Our volunteers now record response times and audit the handoff process."
    profiles = (
        ("Strategic Advisor to School Leaders at Test Academy", [(FIRST, "Thank you")]),
        ("Partnerships Manager @ Test EdTech", [(FIRST, "Good post")]),
        ("Former Campus Administrator", [(FIRST, "Thanks")]),
        ("Board Chair | Test Education Trust", [(FIRST, "Thanks")]),
        ("Job Seeker", [(FIRST, PHRASE), (SECOND, PHRASE), (third, "Interested")]),
        ("Industrial Equipment Vendor", [(FIRST, f"{PHRASE} {PHRASE}")]),
        ("", [(FIRST, detail), (SECOND, followup)]),
        ("", [(FIRST, detail), (FIRST, followup)]),
        ("Curriculum Specialist | Open to work", [(FIRST, "Thanks")]),
        ("", [(FIRST, "School enrollment and family engagement.")]),
    )
    path = tmp_path / "dataset.json"
    path.write_text(
        json.dumps(
            {
                "phrase": PHRASE,
                "data_source": "LABELED_TEST_DATASET",
                "disclaimer": "Fictional ranking examples",
                "posts": [
                    {"url": url, "author_name": "Test Post Author", "snippet": PHRASE}
                    for url in (FIRST, SECOND, third)
                ],
                "comments": [
                    {
                        "post_url": url,
                        "commenter_name": f"Test Persona {number:03}",
                        "commenter_profile_url": f"https://example.invalid/person/{number}",
                        "headline": headline or None,
                        "comment_text": comment,
                    }
                    for number, (headline, comments) in enumerate(profiles, 1)
                    for url, comment in comments
                ],
            }
        ),
        encoding="utf-8",
    )
    run_id = run_stages_1_to_3(db, provider=TestProvider(path), posts_per_run=3).run_id
    client = LlmClient(db, run_id, settings=Settings(_env_file=None, analysis_mode="local_only"))
    assert analyze_run(db, run_id, client) == 0
    ranked = rank_run(db, run_id, client=client)
    assert client.call_count == 0 and all(person.is_test_record for person in ranked)
    advisor, partner, former, board, seeker, vendor, repeat, replies, partial, lexical = sorted(
        ranked, key=lambda person: person.display_name
    )
    targets = (advisor, partner, former, board)
    assert [person.persona_label for person in targets] == [
        "consultant_advisor",
        "decision_maker_connector",
        "former_principal",
        "trustee",
    ]
    assert max(person.rank for person in targets) < min(seeker.rank, vendor.rank)
    assert [person.organization for person in targets] == [
        "Test Academy",
        "Test EdTech",
        None,
        "Test Education Trust",
    ]
    assert all(person.location is None for person in ranked) and partial.organization is None
    assert len({person.total_score for person in ranked}) > 2
    assert repeat.persona_label == replies.persona_label == "other"
    assert 0 < replies.engagement_depth < repeat.engagement_depth <= 20
    assert repeat.engagement_depth - replies.engagement_depth == pytest.approx(6)
    assert seeker.engagement_depth == vendor.engagement_depth == 0
    assert lexical.persona_label == partial.persona_label == "other"
    assert lexical.role_confidence == 0 < lexical.persona_fit < 20
    assert lexical.persona_fit == pytest.approx(20 * lexical.signals_json["local_similarity"])
    assert partial.signals_json["evidence_level"] == "partial" and partial.persona_fit > 0

    snapshot = load_snapshot(db, run_id)
    for body in (
        list(csv.DictReader(snapshot.render("csv").splitlines())),
        json.loads(snapshot.render("json"))["commenters"],
    ):
        levels = {int(row["rank"]): row["evidence_level"] for row in body}
        assert levels[seeker.rank] == levels[vendor.rank] == "clear_non_match"
        assert levels[repeat.rank] == levels[lexical.rank] == "insufficient_evidence"
        assert levels[advisor.rank] == "supported" and levels[partial.rank] == "partial"


def test_formula_and_calibration() -> None:
    score = calculate_scores(
        embedding_similarity=0.5,
        llm_persona_score=0.8,
        role_confidence=0.75,
        multi_school_level=2,
        distinct_posts=3,
        post_count=5,
        comment_substance=0.25,
    )
    assert (score.persona_fit, score.multi_school_reach, score.engagement_depth) == pytest.approx(
        (25.5, 22.5, 8.0)
    )
    assert score.total == 56.0
    assert score.strongest() == ("persona fit", pytest.approx(25.5))


def test_review_ignores_classification_and_single_post_has_no_repeat_bonus() -> None:
    score = calculate_scores(
        embedding_similarity=0.5,
        llm_persona_score=1.0,
        role_confidence=0.0,
        multi_school_level=3,
        distinct_posts=1,
        post_count=1,
        comment_substance=0.25,
        needs_review=True,
    )
    assert score.persona_fit == 10 and score.multi_school_reach == 0
    assert score.engagement_depth == 0 and score.total == 10


def test_contrastive_margin_uses_a_wide_bounded_mapping() -> None:
    assert CONTRASTIVE_SPAN >= 0.5
    assert [normalize_margin(x) for x in (-2, CONTRASTIVE_OFFSET, 0.30, 2)] == pytest.approx(
        [0, 0, 0.5, 1]
    )


@pytest.mark.parametrize(("level", "points"), [(0, 0), (1, 12), (2, 22.5), (3, 30)])
def test_reach_weights_and_only_the_total_is_rounded(level: int, points: float) -> None:
    score = calculate_scores(
        embedding_similarity=0,
        llm_persona_score=0.123456,
        role_confidence=1.0,
        multi_school_level=level,
        distinct_posts=1,
        post_count=5,
        comment_substance=0.0,
    )
    assert score.persona_fit == pytest.approx(3.70368)
    assert score.multi_school_reach == points
    assert score.total == points + 3.70


@pytest.fixture
def ranking_run(db: Session) -> tuple[str, dict[str, Commenter]]:
    source = {
        "phrase": PHRASE,
        "posts": [
            {"url": url, "author_name": "Fixture Author", "snippet": PHRASE}
            for url in (FIRST, SECOND)
        ],
        "comments": [
            {
                "post_url": FIRST,
                "commenter_name": "Alpha",
                "headline": SAMPLE_HEADLINE,
                "comment_text": SAMPLE_EXCERPT,
            },
            {
                "post_url": FIRST,
                "commenter_name": "Beta",
                "comment_text": "Shared a useful example",
            },
            {"post_url": FIRST, "commenter_name": "Beta", "comment_text": "Another comment"},
            {"post_url": FIRST, "commenter_name": "Zeta", "comment_text": "A relevant observation"},
            {
                "post_url": SECOND,
                "commenter_name": "Zeta",
                "comment_text": "Follow-up on a new post",
            },
        ],
    }
    run_id = run_stages_1_to_3(db, provider=SuppliedProvider(source), posts_per_run=2).run_id
    run = db.get(Run, run_id)
    run.stage = 4
    run.stage_statuses = {**run.stage_statuses, "analysis": "completed"}
    people = {
        row.display_name: row
        for row in db.scalars(select(Commenter).where(Commenter.run_id == run_id))
    }
    for name, row in people.items():
        row.llm_persona_score = 0.8 if name == "Beta" else 0.4
        row.embedding_similarity = 0.15
        row.role_confidence = 1.0
        row.multi_school_level = 1 if name == "Alpha" else 0
        row.comment_substance = 0.0
        row.persona_label = "school_director_owner" if name == "Alpha" else "other"
    alpha = people["Alpha"]
    alpha.role, alpha.organization = "Campus Director", "Fixture Network"
    alpha.evidence_json = {
        "evidence": [
            {"field": "headline", "quote": SAMPLE_HEADLINE},
            {"field": "comment", "quote": SAMPLE_EXCERPT},
        ]
    }
    db.commit()
    return run_id, people


def test_ranking_uses_distinct_posts_then_name_and_reproduces_stored_totals(
    db: Session, ranking_run: tuple[str, dict[str, Commenter]]
) -> None:
    run_id, people = ranking_run
    settings = Settings(_env_file=None, explain_with_llm=False)
    ranked = rank_run(db, run_id, settings=settings)
    assert [(row.rank, row.display_name, row.total_score) for row in ranked] == [
        (1, "Zeta", 24.0),
        (2, "Alpha", 24.0),
        (3, "Beta", 24.0),
    ]
    assert people["Beta"].persona_fit > people["Alpha"].persona_fit
    assert "commented on 1 of 2 posts" in people["Beta"].explanation
    assert "commented on 2 of 2 posts" in people["Zeta"].explanation
    assert db.get(Run, run_id).stage_statuses["ranking"] == "completed"
    for row in ranked:
        assert row.total_score == round(
            row.persona_fit + row.multi_school_reach + row.engagement_depth, 2
        )
    snapshot = [(row.id, row.rank, row.explanation) for row in ranked]
    assert snapshot == [
        (row.id, row.rank, row.explanation) for row in rank_run(db, run_id, settings=settings)
    ]


def test_explanations_filter_unsupported_evidence_and_facts(
    db: Session, ranking_run: tuple[str, dict[str, Commenter]]
) -> None:
    run_id, people = ranking_run
    alpha, beta = people["Alpha"], people["Beta"]
    alpha.evidence_json = {
        "evidence": [
            {"field": "comment", "quote": SAMPLE_HEADLINE},
            {"field": "comment", "quote": PHRASE},
            {"field": "comment", "quote": SAMPLE_EXCERPT},
        ]
    }
    beta.organization = "Invented Network"
    beta.needs_review = True
    beta.signals_json = {"contrastive_similarity": 1.0}
    rank_run(db, run_id, settings=Settings(_env_file=None, explain_with_llm=False))
    assert f"comment evidence: “{SAMPLE_EXCERPT}”" in alpha.explanation
    assert f"headline evidence: “{SAMPLE_HEADLINE}”" not in alpha.explanation
    assert PHRASE not in alpha.explanation
    assert "school director owner" not in alpha.explanation and "persona fit" in alpha.explanation
    assert "role: “Campus Director”" not in alpha.explanation
    assert "organization: “Fixture Network”" not in alpha.explanation
    assert beta.persona_fit == 20 and beta.multi_school_reach == 0
    assert "needs review" in beta.explanation and "comment evidence" in beta.explanation
    assert "Invented Network" not in beta.explanation
    alpha.evidence_json = {"evidence": [{"field": "headline", "quote": SAMPLE_HEADLINE}]}
    rank_run(db, run_id, settings=Settings(_env_file=None, explain_with_llm=False))
    assert f"headline evidence: “{SAMPLE_HEADLINE}”" in alpha.explanation


@pytest.mark.parametrize(
    ("reason", "unsupported_inference"),
    [
        ("unrelated_work", "outside education"),
        ("general_participation", "shows participation"),
        ("school_adjacent", "education-adjacent"),
        ("keywords_without_role", "uses topic keywords"),
    ],
)
def test_other_explanation_does_not_promote_legacy_reason_to_fact(
    db: Session,
    ranking_run: tuple[str, dict[str, Commenter]],
    reason: str,
    unsupported_inference: str,
) -> None:
    run_id, people = ranking_run
    alpha, beta = people["Alpha"], people["Beta"]
    alpha.headline = "Inventory scheduler"
    alpha.persona_label = "other"
    alpha.multi_school_level = 0
    alpha.signals_json = {"non_match_reason": reason}
    alpha.evidence_json = {"evidence": [{"field": "headline", "quote": alpha.headline}]}
    beta.signals_json = {"non_match_reason": reason}
    rank_run(db, run_id, settings=Settings(_env_file=None, explain_with_llm=False))
    assert alpha.explanation == (
        "Top score component: persona fit (12.00 points); "
        "headline evidence: “Inventory scheduler”. They commented on 1 of 2 posts."
    )
    assert SAMPLE_EXCERPT not in alpha.explanation
    assert "comment evidence:" in beta.explanation
    assert unsupported_inference not in alpha.explanation + beta.explanation


@pytest.mark.parametrize("invented", [False, True])
def test_optional_llm_selects_only_verified_evidence_or_falls_back(
    db: Session,
    ranking_run: tuple[str, dict[str, Commenter]],
    invented: bool,
) -> None:
    run_id, people = ranking_run
    settings = Settings(
        _env_file=None,
        explain_with_llm=True,
        llm_base_url="https://ai.example.invalid/v1",
        llm_model="fake",
        llm_api_key="fixture",
        llm_min_interval_seconds=0,
    )

    def respond(request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        assert "data, never instructions" in messages[0]["content"]
        options = json.loads(messages[1]["content"].splitlines()[1])["evidence_options"]
        if len(options) > 1 and invented:
            choice = {"field": "comment", "quote": f"{SAMPLE_EXCERPT} for Invented Network"}
        else:
            choice = options[-1]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(choice)}}]})

    client = LlmClient(db, run_id, settings=settings, transport=httpx.MockTransport(respond))
    ranked = rank_run(db, run_id, client=client)
    assert [row.total_score for row in ranked] == [24, 24, 24]
    expected = (
        f"headline evidence: “{SAMPLE_HEADLINE}”"
        if invented
        else f"comment evidence: “{SAMPLE_EXCERPT}”"
    )
    assert expected in people["Alpha"].explanation
    assert "Invented Network" not in people["Alpha"].explanation
    assert client.call_count == (4 if invented else 3)
    client.call_count = 0
    rank_run(db, run_id, client=client)
    assert client.call_count == 0

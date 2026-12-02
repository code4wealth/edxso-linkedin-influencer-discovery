from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator

type PersonaLabel = Literal[
    "consultant_advisor",
    "former_principal",
    "school_director_owner",
    "trustee",
    "edtech_entrepreneur",
    "network_operator",
    "multi_school_professional",
    "decision_maker_connector",
    "other",
]
type NonMatchReason = Literal[
    "unrelated_work", "general_participation", "school_adjacent", "keywords_without_role"
]
type EvidenceLevel = Literal["supported", "partial", "insufficient_evidence", "clear_non_match"]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: Literal["headline", "comment"]
    quote: str = Field(max_length=300)

    @field_validator("quote")
    @classmethod
    def limit_words(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value.split()) <= 25:
            raise ValueError("Quote must contain 1–25 words.")
        return value


class CommenterAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str | None
    organization: str | None
    location: str | None
    persona_label: PersonaLabel
    llm_persona_score: FiniteFloat
    role_confidence: FiniteFloat
    multi_school_level: int
    school_ecosystem_signals: list[str] = Field(max_length=20)
    comment_substance: FiniteFloat
    evidence: list[Evidence] = Field(max_length=12)
    uncertainty_notes: str | None
    non_match_reason: NonMatchReason | None = None

    @field_validator("llm_persona_score", "role_confidence", "comment_substance")
    @classmethod
    def clamp_score(cls, value: float) -> float:
        return min(1.0, max(0.0, value))

    @field_validator("multi_school_level")
    @classmethod
    def clamp_level(cls, value: int) -> int:
        return min(3, max(0, value))


class BatchClassification(CommenterAnalysis):
    commenter_id: str

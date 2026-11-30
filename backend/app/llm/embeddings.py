from dataclasses import dataclass
from math import fsum, hypot

from app.llm.client import InvalidModelOutput, LlmClient
from app.llm.prompts import ANCHORS, NON_SCHOOL_ANCHORS

CONTRASTIVE_OFFSET = 0.05
CONTRASTIVE_SPAN = 0.5


def normalize_margin(margin: float) -> float:
    return max(0.0, min(1.0, (margin - CONTRASTIVE_OFFSET) / CONTRASTIVE_SPAN))


@dataclass(frozen=True, slots=True)
class AnchorMatch:
    label: str
    persona_cosine: float
    non_school_cosine: float

    @property
    def margin(self) -> float:
        return self.persona_cosine - self.non_school_cosine

    @property
    def similarity(self) -> float:
        return normalize_margin(self.margin)


def _unit(vector: list[float]) -> list[float]:
    scale = max(map(abs, vector), default=0)
    if not scale:
        return vector
    scaled = [value / scale for value in vector]
    length = hypot(*scaled)
    return [value / length for value in scaled]


def match_anchors(client: LlmClient, texts: dict[str, str]) -> dict[str, AnchorMatch]:
    if not texts:
        return {}
    anchors = [_unit(vector) for vector in client.embed([*ANCHORS.values(), *NON_SCHOOL_ANCHORS])]
    matches = {}
    vectors = client.embed(list(texts.values()))
    for identifier, vector in zip(texts, vectors, strict=True):
        normalized = _unit(vector)
        if any(len(anchor) != len(normalized) for anchor in anchors):
            raise InvalidModelOutput("Anchor and profile embedding dimensions differ.")
        scores = [
            max(-1.0, min(1.0, fsum(x * y for x, y in zip(anchor, normalized, strict=True))))
            for anchor in anchors
        ]
        label, score = max(zip(ANCHORS, scores[: len(ANCHORS)], strict=True), key=lambda p: p[1])
        matches[identifier] = AnchorMatch(label, score, max(scores[len(ANCHORS) :]))
    return matches

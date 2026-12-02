import re
from collections import Counter
from dataclasses import dataclass
from math import fsum, hypot, log, sqrt

from app.llm.client import InvalidModelOutput, LlmClient
from app.llm.prompts import ANCHORS, NON_SCHOOL_ANCHORS

CONTRASTIVE_OFFSET = 0.05
CONTRASTIVE_SPAN = 0.5
_TERMS = re.compile(r"[^\W_]+")
_STOP_WORDS = frozenset("a an and as at by for from in is it of on or the they to with".split())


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

    @property
    def local_similarity(self) -> float:
        # TF-IDF cosines are nonnegative. Downweight non-school overlap without a dead zone.
        return min(self.persona_cosine, 1.0) * max(0.0, 1 - self.non_school_cosine)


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
        matches[identifier] = _best_match(scores)
    return matches


def _best_match(scores: list[float]) -> AnchorMatch:
    label, score = max(zip(ANCHORS, scores[: len(ANCHORS)], strict=True), key=lambda p: p[1])
    return AnchorMatch(label, score, max(scores[len(ANCHORS) :]))


def _terms(text: str) -> set[str]:
    text = re.sub(r"\bk[-‐‑‒–— ]?12\b", "k12", text.casefold())
    # Binary term frequency keeps repeated words from increasing a profile's score.
    return set(_TERMS.findall(text)) - _STOP_WORDS


def match_local_anchors(texts: dict[str, str]) -> dict[str, AnchorMatch]:
    """Compare sparse TF-IDF vectors against fixed school and non-school anchors."""
    anchors = [_terms(text) for text in (*ANCHORS.values(), *NON_SCHOOL_ANCHORS)]
    frequencies = Counter(term for anchor in anchors for term in anchor)

    def vector(terms: set[str]) -> dict[str, float]:
        weights = {
            term: 1 + log((1 + len(anchors)) / (1 + frequencies[term])) for term in sorted(terms)
        }
        norm = sqrt(fsum(weight**2 for weight in weights.values())) or 1
        return {term: weight / norm for term, weight in weights.items()}

    anchor_vectors = [vector(terms) for terms in anchors]
    matches = {}
    for identifier, text in texts.items():
        profile = vector(_terms(text))
        scores = [
            fsum(profile.get(term, 0.0) * weight for term, weight in anchor.items())
            for anchor in anchor_vectors
        ]
        if any(scores):
            matches[identifier] = _best_match(scores)
    return matches

from itertools import batched
from math import fsum, hypot

from app.llm.client import InvalidModelOutput, LlmClient
from app.llm.prompts import ANCHORS


def _unit(vector: list[float]) -> list[float]:
    scale = max(map(abs, vector), default=0)
    if not scale:
        return vector
    scaled = [value / scale for value in vector]
    length = hypot(*scaled)
    return [value / length for value in scaled]


def match_anchors(client: LlmClient, texts: dict[str, str]) -> dict[str, tuple[str, float]]:
    if not texts:
        return {}
    anchors = [_unit(vector) for vector in client.embed(list(ANCHORS.values()))]
    matches = {}
    for chunk in batched(texts, 32):
        vectors = client.embed([texts[identifier] for identifier in chunk])
        for identifier, vector in zip(chunk, vectors, strict=True):
            normalized = _unit(vector)
            if any(len(anchor) != len(normalized) for anchor in anchors):
                raise InvalidModelOutput("Anchor and profile embedding dimensions differ.")
            scores = (
                fsum(x * y for x, y in zip(anchor, normalized, strict=True)) for anchor in anchors
            )
            label, score = max(zip(ANCHORS, scores, strict=True), key=lambda pair: pair[1])
            matches[identifier] = (label, max(-1.0, min(1.0, score)))
    return matches

import json
from collections.abc import Callable, Sequence
from hashlib import sha256
from time import monotonic, sleep
from typing import Literal

import httpx
from pydantic import BaseModel, Field, FiniteFloat, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import LlmCacheEntry
from app.http_policy import service_endpoint, service_url
from app.llm.prompts import (
    EXPLANATION_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    AnalysisInput,
    classification_prompt,
    explanation_prompt,
)
from app.providers.base import sanitize_comment_fields
from app.schemas.analysis import BatchClassification, CommenterAnalysis, Evidence

type Service = Literal["llm", "embedding"]
type CacheValue = str | list[float] | dict[str, object]


class LlmClientError(RuntimeError):
    """Safe errors; no request or response bodies are included."""


class InvalidModelOutput(LlmClientError):
    pass


class _Message(BaseModel):
    content: str


class _Choice(BaseModel):
    message: _Message


class _Chat(BaseModel):
    choices: list[_Choice] = Field(min_length=1)


class _Vector(BaseModel):
    index: int
    embedding: list[FiniteFloat] = Field(min_length=1)


class _Embeddings(BaseModel):
    data: list[_Vector]


_BATCH = TypeAdapter(list[BatchClassification])
_VECTOR = TypeAdapter(list[FiniteFloat])
_NEEDS_REVIEW = "needs_review"


def content_hash(*values: object) -> str:
    return sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _clean_note(value: str | None) -> str | None:
    cleaned, _ = sanitize_comment_fields({"headline": value})
    text = cleaned["headline"]
    return (text[:280] or None) if isinstance(text, str) else None


def ground_analysis(analysis: CommenterAnalysis, item: AnalysisInput) -> CommenterAnalysis:
    def found(quote: str, texts: Sequence[str]) -> bool:
        return any(quote.casefold() in text.casefold() for text in texts)

    evidence = [
        entry
        for entry in analysis.evidence
        if found(entry.quote, (item.headline,) if entry.field == "headline" else item.comments)
    ]
    profile = (item.headline, *item.comments)
    facts: dict[str, object] = {}
    for field in ("role", "organization", "location"):
        value = _clean_note(getattr(analysis, field))
        facts[field] = value if value and found(value, profile) else None
    signals = [
        cleaned for signal in analysis.school_ecosystem_signals if (cleaned := _clean_note(signal))
    ]
    penalty = 0.2 if len(evidence) != len(analysis.evidence) else 0
    return analysis.model_copy(
        update={
            **facts,
            "evidence": evidence,
            "school_ecosystem_signals": signals,
            "role_confidence": max(0, analysis.role_confidence - penalty),
            "uncertainty_notes": _clean_note(analysis.uncertainty_notes),
        }
    )


class LlmClient:
    def __init__(
        self,
        session: Session,
        run_id: str,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        wait: Callable[[float], None] = sleep,
        max_calls: int | None = None,
    ) -> None:
        self.session = session
        self.run_id = run_id
        self.settings = settings or get_settings()
        self.transport = transport
        self.wait = wait
        self.max_calls = max_calls
        self.call_count = 0
        self.deadline: float | None = None

    def _service(self, kind: Service) -> tuple[httpx.URL, str, str]:
        settings = self.settings
        if kind == "llm":
            base = settings.llm_base_url
            key = settings.llm_api_key.get_secret_value()
            model = settings.llm_model
            path = "chat/completions"
        else:
            base = settings.embedding_base_url
            key = settings.embedding_api_key.get_secret_value()
            model = settings.embedding_model
            path = "embeddings"
        prefix = kind.upper()
        if not (base.strip() and key.strip() and model.strip()):
            raise LlmClientError(f"Set {prefix}_BASE_URL, {prefix}_API_KEY, and {prefix}_MODEL.")
        try:
            return service_endpoint(service_url(base), path), key, model
        except ValueError:
            raise LlmClientError(f"Invalid or prohibited {prefix}_BASE_URL.") from None

    def ensure_ready(self) -> None:
        self._service("llm")
        self._service("embedding")

    def _key(self, service: Service, namespace: str, *data: object) -> str:
        endpoint, _, model = self._service(service)
        return content_hash(str(endpoint), model, namespace, *data)

    def _cached(self, key: str) -> CacheValue | None:
        row = self.session.get(LlmCacheEntry, (self.run_id, key))
        return row.payload if row else None

    def _store(self, key: str, payload: CacheValue) -> None:
        self.session.add(LlmCacheEntry(run_id=self.run_id, key=key, payload=payload))

    def _post(self, service: Service, data: dict[str, object]) -> httpx.Response:
        endpoint, key, model = self._service(service)
        headers = {"Authorization": f"Bearer {key}"}
        for attempt in range(3):
            remaining = self.deadline - monotonic() if self.deadline is not None else 15.0
            if remaining <= 0:
                raise LlmClientError("Model deadline exceeded.")
            if self.max_calls is not None and self.call_count >= self.max_calls:
                raise LlmClientError("Model request budget exhausted.")
            self.call_count += 1
            try:
                with httpx.Client(
                    transport=self.transport,
                    timeout=min(15, remaining),
                    trust_env=False,
                    follow_redirects=False,
                ) as client:
                    response = client.post(endpoint, headers=headers, json={"model": model, **data})
            except httpx.RequestError:
                if attempt == 2:
                    raise LlmClientError("Model connection failed after retries.") from None
            else:
                if response.is_success:
                    return response
                if response.status_code < 500 or attempt == 2:
                    raise LlmClientError(f"Model request failed (HTTP {response.status_code}).")
            self.wait(0.25 * 2**attempt)
        raise AssertionError("Unreachable retry state")

    def _validated[T](
        self,
        service: Service,
        data: dict[str, object],
        parse: Callable[[httpx.Response], T],
    ) -> T:
        for _ in range(2):
            response = self._post(service, data)
            try:
                return parse(response)
            except (ValidationError, InvalidModelOutput):
                continue
        raise InvalidModelOutput("Model response failed structured validation twice.")

    def structured_chat[T](
        self,
        system: str,
        prompt: str,
        parse: Callable[[str], T],
    ) -> T:
        return self._validated(
            "llm",
            {
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ]
            },
            lambda response: parse(
                _Chat.model_validate_json(response.content).choices[0].message.content
            ),
        )

    def classify(self, items: dict[str, AnalysisInput]) -> dict[str, CommenterAnalysis | None]:
        keys = {
            i: self._key("llm", "classification-v1", SYSTEM_PROMPT, item.text())
            for i, item in items.items()
        }
        parsed: dict[str, CommenterAnalysis | None] = {}
        missing: dict[str, str] = {}
        for identifier, key in keys.items():
            if key in missing or key in parsed:
                continue
            cached = self._cached(key)
            if cached is None:
                missing[key] = identifier
            elif cached == _NEEDS_REVIEW:
                parsed[key] = None
            else:
                parsed[key] = CommenterAnalysis.model_validate(cached)

        if missing:
            batch = {identifier: items[identifier] for identifier in missing.values()}

            def parse(text: str) -> list[BatchClassification]:
                rows = _BATCH.validate_json(text)
                if len(rows) != len(batch) or {row.commenter_id for row in rows} != batch.keys():
                    raise InvalidModelOutput("Mismatched classification IDs.")
                return rows

            try:
                rows = self.structured_chat(SYSTEM_PROMPT, classification_prompt(batch), parse)
            except InvalidModelOutput:
                # Cache the review outcome, not the rejected response. Existing hits remain valid.
                rows = []
                for key in missing:
                    self._store(key, _NEEDS_REVIEW)
                    parsed[key] = None

            for row in rows:
                identifier = row.commenter_id
                classification = CommenterAnalysis.model_validate(
                    row.model_dump(exclude={"commenter_id"})
                )
                grounded = ground_analysis(classification, batch[identifier])
                key = keys[identifier]
                self._store(key, grounded.model_dump(mode="json"))
                parsed[key] = grounded
        return {identifier: parsed[key] for identifier, key in keys.items()}

    def select_evidence(
        self, candidates: list[Evidence], *, persona: str, component: str
    ) -> Evidence | None:
        """A model can choose a verified quote, but cannot add any text to the explanation."""
        prompt = explanation_prompt(candidates, persona, component)
        key = self._key("llm", "explanation-v1", EXPLANATION_SYSTEM_PROMPT, prompt)

        def accept(proposed: Evidence) -> Evidence:
            for candidate in candidates:
                if (
                    proposed.field == candidate.field
                    and proposed.quote.casefold() == candidate.quote.casefold()
                ):
                    return candidate
            raise InvalidModelOutput("Explanation selected unsupported evidence.")

        cached = self._cached(key)
        if cached == _NEEDS_REVIEW:
            return None
        if cached is not None:
            return accept(Evidence.model_validate(cached))
        try:
            chosen = self.structured_chat(
                EXPLANATION_SYSTEM_PROMPT,
                prompt,
                lambda text: accept(Evidence.model_validate_json(text)),
            )
        except InvalidModelOutput:
            self._store(key, _NEEDS_REVIEW)
            return None
        self._store(key, chosen.model_dump(mode="json"))
        return chosen

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        keys = [self._key("embedding", "embedding-v1", text) for text in texts]
        vectors: dict[str, list[float]] = {}
        missing = {}
        for key, text in zip(keys, texts, strict=True):
            if key in vectors or key in missing:
                continue
            if (cached := self._cached(key)) is None:
                missing[key] = text
            else:
                vectors[key] = _VECTOR.validate_python(cached)
        if missing:

            def parse(response: httpx.Response) -> list[_Vector]:
                rows = sorted(
                    _Embeddings.model_validate_json(response.content).data,
                    key=lambda row: row.index,
                )
                if [row.index for row in rows] != list(range(len(missing))) or len(
                    {len(row.embedding) for row in rows}
                ) != 1:
                    raise InvalidModelOutput("Mismatched embedding vectors.")
                return rows

            rows = self._validated("embedding", {"input": list(missing.values())}, parse)
            for key, row in zip(missing, rows, strict=True):
                self._store(key, row.embedding)
                vectors[key] = row.embedding
        return [vectors[key] for key in keys]

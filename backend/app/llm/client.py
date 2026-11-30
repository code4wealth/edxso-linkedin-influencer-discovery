import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from itertools import batched
from threading import Lock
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


class ModelHTTPError(LlmClientError):
    def __init__(self, service: Service, status: int) -> None:
        self.status = status
        super().__init__(f"{service} request failed (HTTP {status}).")


class _Message(BaseModel):
    content: str


class _Choice(BaseModel):
    message: _Message


class _Chat(BaseModel):
    choices: list[_Choice] = Field(min_length=1)


class _Vector(BaseModel):
    index: int | None = None
    embedding: list[FiniteFloat] = Field(min_length=1)


class _Embeddings(BaseModel):
    data: list[_Vector]


_BATCH = TypeAdapter(list[BatchClassification])
_VECTOR = TypeAdapter(list[FiniteFloat])
_NEEDS_REVIEW = "needs_review"
_RETRYABLE = {429, 500, 502, 503, 504}
_FENCE = re.compile(r"\A```(?:json)?\s*(.*?)\s*```\Z", re.IGNORECASE | re.DOTALL)
_REQUEST_LOCK = Lock()
EMBEDDING_BATCH_LIMIT = 50


def _retry_delay(attempt: int, header: str | None) -> float:
    delay = float(2 ** (attempt + 1))
    if not header:
        return delay
    try:
        if header.isascii() and header.isdigit():
            return max(delay, float(int(header)))
        date = parsedate_to_datetime(header).astimezone(UTC)
        return max(delay, (date - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return delay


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
        self.max_calls = max_calls if max_calls is not None else self.settings.llm_max_calls
        self.call_count = 0
        self.deadline: float | None = None
        self.use_response_format = self.settings.llm_use_response_format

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

    def _send(self, service: Service, data: dict[str, object]) -> httpx.Response:
        with _REQUEST_LOCK:
            remaining = self.deadline - monotonic() if self.deadline is not None else 60.0
            if remaining <= 0:
                raise LlmClientError("Model deadline exceeded.")
            if self.max_calls is not None and self.call_count >= self.max_calls:
                raise LlmClientError("Model request budget exhausted.")
            endpoint, key, model = self._service(service)
            self.call_count += 1
            with httpx.Client(
                transport=self.transport,
                timeout=min(60, remaining),
                trust_env=False,
                follow_redirects=False,
            ) as client:
                return client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, **data},
                )

    def _post(self, service: Service, data: dict[str, object]) -> httpx.Response:
        for attempt in range(6):
            try:
                response = self._send(service, data)
            except httpx.RequestError:
                error = LlmClientError(f"{service} connection failed.")
                delay = _retry_delay(attempt, None)
            else:
                if response.is_success:
                    return response
                error = ModelHTTPError(service, response.status_code)
                if response.status_code not in _RETRYABLE:
                    raise error
                delay = _retry_delay(attempt, response.headers.get("Retry-After"))
            if attempt == 5 or (self.deadline is not None and monotonic() + delay >= self.deadline):
                raise error from None
            if self.max_calls is not None and self.call_count >= self.max_calls:
                raise LlmClientError("Model request budget exhausted.") from None
            self.wait(delay)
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
        for repair in (False, True):
            instruction = system
            if repair:
                instruction += (
                    "\nRepair: produce valid JSON only, with every required field and ID."
                )
            data = {
                "messages": [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": prompt},
                ]
            }
            if self.use_response_format:
                try:
                    response = self._post(
                        "llm", {**data, "response_format": {"type": "json_object"}}
                    )
                except ModelHTTPError as error:
                    if error.status not in {400, 415, 422}:
                        raise
                    self.use_response_format = False
                    response = self._post("llm", data)
            else:
                response = self._post("llm", data)
            try:
                content = (
                    _Chat.model_validate_json(response.content).choices[0].message.content.strip()
                )
                fenced = _FENCE.fullmatch(content)
                return parse(fenced[1] if fenced else content)
            except (ValidationError, InvalidModelOutput, json.JSONDecodeError):
                continue
        raise InvalidModelOutput("Chat response failed structured validation twice.")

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
                payload = json.loads(text)
                rows = _BATCH.validate_python(
                    payload.get("classifications") if isinstance(payload, dict) else payload
                )
                if len(rows) != len(batch) or {row.commenter_id for row in rows} != batch.keys():
                    raise InvalidModelOutput("Mismatched classification IDs.")
                return rows

            try:
                rows = self.structured_chat(SYSTEM_PROMPT, classification_prompt(batch), parse)
            except LlmClientError as error:
                rows = []
                for key in missing:
                    # A malformed answer is cacheable; an outage or budget limit is not.
                    if isinstance(error, InvalidModelOutput):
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
        for chunk in batched(missing, EMBEDDING_BATCH_LIMIT):

            def parse(response: httpx.Response, count: int = len(chunk)) -> list[_Vector]:
                data = _Embeddings.model_validate_json(response.content).data
                # Gemini omits its zero-valued index. All other indices remain explicit.
                allow_omitted_zero = (
                    response.request.url.host == "generativelanguage.googleapis.com"
                )
                indices = [
                    0 if row.index is None and allow_omitted_zero else row.index for row in data
                ]
                if None in indices:
                    raise InvalidModelOutput("Embedding index is missing.")
                rows = [
                    row for _, row in sorted(zip(indices, data, strict=True), key=lambda p: p[0])
                ]
                if (
                    sorted(indices) != list(range(count))
                    or len({len(row.embedding) for row in rows}) != 1
                ):
                    raise InvalidModelOutput("Mismatched embedding vectors.")
                return rows

            rows = self._validated("embedding", {"input": [missing[key] for key in chunk]}, parse)
            for key, row in zip(chunk, rows, strict=True):
                self._store(key, row.embedding)
                vectors[key] = row.embedding
        return [vectors[key] for key in keys]

import json
import logging
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from itertools import batched
from random import uniform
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

type ChatService = Literal["llm", "llm_fallback"]
type Service = Literal["llm", "llm_fallback", "embedding"]
type CacheValue = str | list[float] | dict[str, object]


class LlmClientError(RuntimeError):
    """Safe errors; no request or response bodies are included."""


class InvalidModelOutput(LlmClientError):
    pass


class TruncatedChatOutput(InvalidModelOutput):
    pass


class EmptyChatOutput(InvalidModelOutput):
    pass


class ModelUnavailable(LlmClientError):
    pass


class ModelHTTPError(LlmClientError):
    def __init__(self, service: Service, status: int) -> None:
        self.status = status
        super().__init__(f"{service} request failed (HTTP {status}).")


class _Message(BaseModel):
    content: str | None = None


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
_last_chat_started: float | None = None
EMBEDDING_BATCH_LIMIT = 50
_FINISH_REASONS = {"stop", "length", "content_filter", "tool_calls", "function_call"}
_GROQ_GPT_OSS = {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
_GROQ_COMPLETION_BUDGET = 4096
_JSON_REPAIR_INSTRUCTION = "\nRepair: produce valid JSON only, with every required field and ID."
_CHAT_SERVICES: tuple[ChatService, ...] = ("llm", "llm_fallback")
_log = logging.getLogger(__name__)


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
    unsupported_persona = analysis.persona_label != "other" and not evidence
    if unsupported_persona:
        return analysis.model_copy(
            update={
                **facts,
                "persona_label": "other",
                "llm_persona_score": 0.0,
                "multi_school_level": 0,
                "school_ecosystem_signals": [],
                "evidence": [],
                "role_confidence": 0.0,
                "non_match_reason": None,
                "uncertainty_notes": "The proposed persona had no verified quotation.",
            }
        )
    return analysis.model_copy(
        update={
            **facts,
            "evidence": evidence,
            "school_ecosystem_signals": signals,
            "role_confidence": max(0, analysis.role_confidence - penalty),
            "uncertainty_notes": _clean_note(analysis.uncertainty_notes),
            "non_match_reason": (
                analysis.non_match_reason
                if analysis.persona_label == "other"
                and any(e.field == "headline" for e in evidence)
                else None
            ),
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
        clock: Callable[[], float] = monotonic,
        jitter: Callable[[float, float], float] = uniform,
        max_calls: int | None = None,
    ) -> None:
        self.session = session
        self.run_id = run_id
        self.settings = settings or get_settings()
        self.transport = transport
        self.wait = wait
        self.clock = clock
        self.jitter = jitter
        self.max_calls = max_calls if max_calls is not None else self.settings.llm_max_calls
        self.call_count = 0
        self.token_usage = dict.fromkeys(("prompt_tokens", "completion_tokens", "total_tokens"), 0)
        self.deadline: float | None = None
        self.use_response_format = self.settings.llm_use_response_format
        self._plain_chat: set[ChatService] = set()
        self._open_circuits: set[ChatService] = set()
        self._failures: dict[ChatService, int] = {}

    def _chat_services(self) -> tuple[ChatService, ...]:
        return tuple(kind for kind in _CHAT_SERVICES if self._configured_service(kind) is not None)

    @property
    def chat_configured(self) -> bool:
        return bool(self._chat_services())

    @property
    def embeddings_configured(self) -> bool:
        return self._configured_service("embedding") is not None

    @property
    def chat_unavailable(self) -> bool:
        return all(service in self._open_circuits for service in self._chat_services())

    def _configured_service(self, kind: Service) -> tuple[httpx.URL, str, str] | None:
        settings = self.settings
        if settings.analysis_mode == "local_only":
            return None
        if kind == "llm":
            base = settings.llm_base_url
            key = settings.llm_api_key.get_secret_value()
            model = settings.llm_model
            path = "chat/completions"
        elif kind == "llm_fallback":
            base = settings.llm_fallback_base_url
            key = settings.llm_fallback_api_key.get_secret_value()
            model = settings.llm_fallback_model
            path = "chat/completions"
        else:
            base = settings.embedding_base_url
            key = settings.embedding_api_key.get_secret_value()
            model = settings.embedding_model
            path = "embeddings"
        if not (base.strip() and key.strip() and model.strip()):
            return None
        try:
            return service_endpoint(service_url(base), path), key, model
        except ValueError:
            return None

    def _service(self, kind: Service) -> tuple[httpx.URL, str, str]:
        service = self._configured_service(kind)
        if service is None:
            raise ModelUnavailable(f"{kind} service is unavailable.")
        return service

    def _key(self, service: Service, namespace: str, *data: object) -> str:
        if service == "llm":
            endpoints = [
                (str(url), model) for url, _, model in map(self._service, self._chat_services())
            ]
            return content_hash(endpoints, namespace, *data)
        endpoint, _, model = self._service(service)
        return content_hash(str(endpoint), model, namespace, *data)

    def _cached(self, key: str) -> CacheValue | None:
        row = self.session.get(LlmCacheEntry, (self.run_id, key))
        return row.payload if row else None

    def _store(self, key: str, payload: CacheValue) -> None:
        self.session.add(LlmCacheEntry(run_id=self.run_id, key=key, payload=payload))

    def _chat_failure(
        self, status: int | None, error: Exception, finish: str | None = None, length: int = 0
    ) -> None:
        _log.warning(
            "run_id=%s call=%d http_status=%s finish_reason=%s content_length=%d error_type=%s",
            self.run_id,
            self.call_count,
            status,
            finish if finish in _FINISH_REASONS else "unknown",
            length,
            type(error).__name__,
        )

    def _count_usage(self, payload: object) -> None:
        usage = payload.get("usage") if isinstance(payload, dict) else None
        if isinstance(usage, dict):
            for key in self.token_usage:
                value = usage.get(key)
                if type(value) is int and value >= 0:
                    self.token_usage[key] += value

    def _send(self, service: Service, data: dict[str, object]) -> httpx.Response:
        global _last_chat_started
        if self.settings.analysis_mode == "local_only":
            raise ModelUnavailable("Model requests are disabled in local-only analysis.")
        with _REQUEST_LOCK:
            if self.max_calls is not None and self.call_count >= self.max_calls:
                raise ModelUnavailable("Model request budget exhausted.")
            now = self.clock()
            remaining = self.deadline - now if self.deadline is not None else 60.0
            interval = self.settings.llm_min_interval_seconds
            pace_chat = service != "embedding" and interval > 0
            delay = 0.0
            if pace_chat and _last_chat_started is not None:
                delay = max(0.0, _last_chat_started + interval - now)
            if self.deadline is not None and delay >= remaining:
                raise ModelUnavailable("Model deadline exceeded.")
            if delay:
                self.wait(delay)
                if self.deadline is not None:
                    remaining = self.deadline - self.clock()
                    if remaining <= 0:
                        raise ModelUnavailable("Model deadline exceeded.")
            endpoint, key, model = self._service(service)
            self.call_count += 1
            with httpx.Client(
                transport=self.transport,
                timeout=min(60 if service == "embedding" else 12, remaining),
                trust_env=False,
                follow_redirects=False,
            ) as client:
                if pace_chat:
                    _last_chat_started = self.clock()
                return client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, **data},
                )

    def _post(self, service: Service, data: dict[str, object]) -> httpx.Response:
        if service != "embedding" and service in self._open_circuits:
            raise ModelUnavailable("Chat circuit is open for this run.")
        for attempt in range(6):
            status = None
            header = None
            try:
                response = self._send(service, data)
            except httpx.RequestError as exc:
                if service != "embedding":
                    self._chat_failure(None, exc)
                error = ModelUnavailable(f"{service} connection failed.")
            else:
                status = response.status_code
                if response.is_success:
                    if service == "embedding":
                        try:
                            self._count_usage(response.json())
                        except (ValueError, UnicodeError):
                            pass  # The embedding validator handles malformed responses.
                    else:
                        self._failures[service] = 0
                    return response
                error = ModelHTTPError(service, status)
                if service != "embedding":
                    self._chat_failure(status, error)
                header = response.headers.get("Retry-After")
            if service != "embedding":
                outage = status is None or 500 <= status < 600
                self._failures[service] = self._failures.get(service, 0) + 1 if outage else 0
                trip_after = 2 if service == "llm" and len(self._chat_services()) == 2 else 6
                if self._failures[service] >= trip_after or status in {401, 403, 404}:
                    self._open_circuits.add(service)
                    raise error from None
            if (
                status is not None
                and status not in _RETRYABLE
                and not (service != "embedding" and 500 <= status < 600)
            ):
                raise error
            base = _retry_delay(attempt, None)
            delay = max(_retry_delay(attempt, header), base + self.jitter(0, base / 4))
            if attempt == 5 or (
                self.deadline is not None and self.clock() + delay >= self.deadline
            ):
                if service != "embedding":
                    self._open_circuits.add(service)
                raise error from None
            if self.max_calls is not None and self.call_count >= self.max_calls:
                raise ModelUnavailable("Model request budget exhausted.") from None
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
        for service in self._chat_services():
            if service in self._open_circuits:
                continue
            try:
                return self._structured_chat_on(service, system, prompt, parse)
            except (ModelUnavailable, ModelHTTPError) as error:
                if isinstance(error, ModelHTTPError) and service not in self._open_circuits:
                    raise
                if self.max_calls is not None and self.call_count >= self.max_calls:
                    raise
        raise ModelUnavailable("No chat provider available for this run.")

    def _structured_chat_on[T](
        self, service: ChatService, system: str, prompt: str, parse: Callable[[str], T]
    ) -> T:
        endpoint, _, model = self._service(service)
        # Groq documents JSON Object Mode and low reasoning effort for these GPT-OSS models.
        groq_gpt_oss = endpoint.host == "api.groq.com" and model in _GROQ_GPT_OSS
        completion_budget = _GROQ_COMPLETION_BUDGET
        for repair in (False, True):
            instruction = system + _JSON_REPAIR_INSTRUCTION if repair else system
            data: dict[str, object] = {
                "messages": [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": prompt},
                ]
            }
            if groq_gpt_oss:
                data.update(
                    reasoning_effort="low",
                    include_reasoning=False,
                    max_completion_tokens=completion_budget,
                )
            if self.use_response_format and service not in self._plain_chat:
                try:
                    response = self._post(
                        service, {**data, "response_format": {"type": "json_object"}}
                    )
                except ModelHTTPError as error:
                    if error.status not in {400, 415, 422}:
                        raise
                    self._plain_chat.add(service)
                    response = self._post(service, data)
            else:
                response = self._post(service, data)
            finish, length = None, 0
            try:
                payload = response.json()
                self._count_usage(payload)
                if isinstance(payload, dict) and isinstance(
                    choices := payload.get("choices"), list
                ):
                    if choices and isinstance(choice := choices[0], dict):
                        reason, message = choice.get("finish_reason"), choice.get("message")
                        finish = reason if isinstance(reason, str) else None
                        if isinstance(message, dict) and isinstance(
                            raw := message.get("content"), str
                        ):
                            length = len(raw)
                if finish == "length":
                    raise TruncatedChatOutput("Chat completion reached its token limit.")
                content = (_Chat.model_validate(payload).choices[0].message.content or "").strip()
                if not content:
                    raise EmptyChatOutput("Chat completion contained no answer.")
                fenced = _FENCE.fullmatch(content)
                return parse(fenced[1] if fenced else content)
            except (
                ValidationError,
                InvalidModelOutput,
                json.JSONDecodeError,
                UnicodeError,
            ) as error:
                self._chat_failure(response.status_code, error, finish, length)
                if isinstance(error, (TruncatedChatOutput, EmptyChatOutput)):
                    completion_budget = 2 * _GROQ_COMPLETION_BUDGET
        raise InvalidModelOutput("Chat response failed structured validation twice.")

    def classify(
        self, items: dict[str, AnalysisInput], *, retry_review: bool = False
    ) -> dict[str, CommenterAnalysis | None]:
        system_prompt = SYSTEM_PROMPT
        prompt_version = content_hash(system_prompt, _JSON_REPAIR_INSTRUCTION)
        # Key the rendered user prompt without depending on a generated commenter ID.
        keys = {
            identifier: self._key(
                "llm", "classification-v2", prompt_version, classification_prompt({"": item})
            )
            for identifier, item in items.items()
        }
        parsed: dict[str, CommenterAnalysis | None] = {}
        missing: dict[str, str] = {}
        for identifier, key in keys.items():
            if key in missing or key in parsed:
                continue
            entry = self.session.get(LlmCacheEntry, (self.run_id, key))
            if entry is None:
                missing[key] = identifier
            elif entry.payload == _NEEDS_REVIEW:
                if retry_review:
                    self.session.delete(entry)
                    self.session.flush()
                    missing[key] = identifier
                else:
                    parsed[key] = None
            else:
                parsed[key] = CommenterAnalysis.model_validate(entry.payload)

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
                if self.chat_unavailable:
                    raise ModelUnavailable("Chat unavailable for this run.")
                rows = self.structured_chat(system_prompt, classification_prompt(batch), parse)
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
        if self.chat_unavailable:
            return None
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
                indices = [row.index for row in data]
                if len(data) != count or len({len(row.embedding) for row in data}) != 1:
                    raise InvalidModelOutput("Mismatched embedding vectors.")
                if all(index is None for index in indices):
                    return data
                if allow_omitted_zero and indices.count(None) == 1 and 0 not in indices:
                    indices = [0 if index is None else index for index in indices]
                if any(index is None for index in indices):
                    if all(index is None or index == i for i, index in enumerate(indices)):
                        return data
                    raise InvalidModelOutput("Ambiguous embedding order.")
                if sorted(indices) != list(range(count)):
                    raise InvalidModelOutput("Mismatched embedding indices.")
                return [row for _, row in sorted(zip(indices, data, strict=True))]

            rows = self._validated("embedding", {"input": [missing[key] for key in chunk]}, parse)
            for key, row in zip(chunk, rows, strict=True):
                self._store(key, row.embedding)
                vectors[key] = row.embedding
        output = [vectors[key] for key in keys]
        if len({len(vector) for vector in output}) > 1:
            raise InvalidModelOutput("Embedding dimensions differ across requests.")
        return output

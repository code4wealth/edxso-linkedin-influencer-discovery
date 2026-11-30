from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import sleep

import httpx

from app.config import Settings, get_settings
from app.http_policy import service_endpoint, service_url
from app.providers.base import DataProvider, ProviderDataError, ProviderNotConfigured
from app.providers.common import parse_comment, report_comments, select_posts, validate_record
from app.schemas.provider import CommentRecord, PostRecord, ProviderResult

_MISSING = object()


def _dig(value: object, path: str) -> object:
    for key in path.split(".") if path else ():
        if not isinstance(value, dict) or key not in value:
            return _MISSING
        value = value[key]
    return value


def _retry_after(header: str | None) -> float:
    if header is None:
        return 1
    try:
        if header.isdigit():
            return float(int(header))
        date = parsedate_to_datetime(header)
        return max(0, (date.astimezone(UTC) - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 1


class ApiProvider(DataProvider):
    """Read an authorized vendor's JSON API. Never follow redirects or pagination URLs."""

    name = "api"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        wait: Callable[[float], None] = sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.display_name = self.settings.data_provider_name or "licensed provider"
        self.transport = transport
        self.wait = wait
        try:
            base = self.settings.data_provider_base_url
            self.base = service_url(base) if base else None
            if self.base is not None:
                self.search_url = service_endpoint(
                    self.base, self.settings.data_provider_search_path
                )
                self.comments_url = service_endpoint(
                    self.base, self.settings.data_provider_comments_path
                )
        except ValueError as exc:
            raise ProviderDataError(str(exc)) from None

    def is_configured(self) -> bool:
        return self.base is not None and bool(
            self.settings.data_provider_api_key.get_secret_value().strip()
        )

    def _require_configuration(self) -> None:
        if not self.is_configured():
            raise ProviderNotConfigured("Set DATA_PROVIDER_BASE_URL and DATA_PROVIDER_API_KEY.")

    def _get(self, url: httpx.URL, params: dict[str, str | int]) -> object:
        headers = {
            "Authorization": f"Bearer {self.settings.data_provider_api_key.get_secret_value()}"
        }
        try:
            for attempt in range(2):
                with httpx.Client(
                    transport=self.transport, timeout=15, trust_env=False, follow_redirects=False
                ) as client:
                    response = client.get(url, params=params, headers=headers)
                if response.status_code == 429:
                    delay = _retry_after(response.headers.get("Retry-After"))
                    if attempt == 0 and delay <= 60:
                        self.wait(delay)
                        continue
                    raise ProviderDataError(
                        "Vendor rate limit reached (HTTP 429). Try again later."
                    )
                if not response.is_success:
                    raise ProviderDataError(f"Vendor request failed (HTTP {response.status_code}).")
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            if isinstance(exc, ProviderDataError):
                raise
            raise ProviderDataError("Vendor connection or JSON response failed.") from None
        raise AssertionError("Unreachable retry state")

    def _mapped(self, payload: object, kind: str, fields: set[str]) -> list[dict[str, object]]:
        mapping = self.settings.data_provider_field_mapping.get(kind, {})
        path = mapping.get("_items")
        items = (
            _dig(payload, path)
            if path is not None
            else payload.get(kind)
            if isinstance(payload, dict)
            else payload
        )
        if not isinstance(items, list):
            raise ProviderDataError(f"Vendor {kind} response did not contain a list.")
        rows = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise ProviderDataError(f"Vendor {kind}[{index}] must be an object.")
            rows.append(
                {
                    field: value
                    for field in fields
                    if (value := _dig(item, mapping.get(field, field))) is not _MISSING
                }
            )
        return rows

    def discover_posts(
        self, phrase: str, limit: int = 5
    ) -> tuple[list[PostRecord], ProviderResult]:
        self._require_configuration()
        if limit < 1:
            raise ValueError("Post limit must be at least 1.")
        raw = self._get(self.search_url, {"phrase": phrase, "limit": limit})
        rows = self._mapped(raw, "posts", set(PostRecord.model_fields) - {"phrase_match"})
        posts = [
            validate_record(PostRecord, row, f"posts[{index}]") for index, row in enumerate(rows)
        ]
        result = ProviderResult(data_source="API")
        return select_posts(posts, phrase, limit, result), result

    def fetch_comments(
        self, posts: Sequence[PostRecord]
    ) -> tuple[list[CommentRecord], ProviderResult]:
        self._require_configuration()
        result = ProviderResult(data_source="API")
        comments = []
        redactions = 0
        for post in posts:
            params = {"post_url": post.url}
            if post.provider_ref:
                params["post_id"] = post.provider_ref
            raw = self._get(self.comments_url, params)
            rows = self._mapped(raw, "comments", set(CommentRecord.model_fields))
            for index, row in enumerate(rows):
                if row.get("post_url") not in (None, post.url):
                    raise ProviderDataError(
                        f"comments[{index}].post_url: outside the requested post."
                    )
                row["post_url"] = post.url
                comment, count = parse_comment(row, f"comments[{index}]")
                comments.append(comment)
                redactions += count
        report_comments(posts, comments, redactions, result)
        return comments, result

from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import partial
from time import sleep

import httpx

from app.config import Settings, get_settings
from app.http_policy import service_endpoint, service_url
from app.pipeline.dedupe import normalize_url
from app.providers.base import DataProvider, ProviderDataError, ProviderNotConfigured
from app.providers.common import (
    parse_comment,
    post_warning_label,
    posted_at_key,
    report_comments,
    select_posts,
    validate_record,
)
from app.schemas.provider import CommentRecord, PostRecord, ProviderResult

_MISSING = object()
_RETRYABLE = {429, 503}
_MAX_RETRY_WAIT = 60


def _dig(value: object, path: str) -> object:
    for key in path.split(".") if path else ():
        if not isinstance(value, dict) or key not in value:
            return _MISSING
        value = value[key]
    return value


def _retry_after(header: str | None, fallback: float) -> float:
    if not header:
        return fallback
    header = header.strip()
    try:
        if header.isascii() and header.isdigit():
            return float(header)
        date = parsedate_to_datetime(header)
        date = date if date.tzinfo else date.replace(tzinfo=UTC)
        return max(0, (date - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return fallback


class ApiProvider(DataProvider):
    """Read an authorized vendor's JSON API using only configured endpoints."""

    name = "api"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        wait: Callable[[float], None] = sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.transport = transport
        self.wait = wait
        self._paused = False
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
        if self._paused:
            raise ProviderDataError("Further requests to the vendor are paused for this run.")
        headers = {
            "Authorization": f"Bearer {self.settings.data_provider_api_key.get_secret_value()}"
        }
        waited = 0.0
        try:
            with httpx.Client(
                transport=self.transport, timeout=15, trust_env=False, follow_redirects=False
            ) as client:
                for attempt in range(3):
                    response = client.get(url, params=params, headers=headers)
                    if response.is_success:
                        return response.json()
                    if response.status_code in _RETRYABLE:
                        if attempt < 2:
                            delay = _retry_after(response.headers.get("Retry-After"), 2**attempt)
                            if waited + delay <= _MAX_RETRY_WAIT:
                                self.wait(delay)
                                waited += delay
                                continue
                        # This adapter is scoped to the run. Do not bypass backoff on another post.
                        self._paused = True
                    if response.status_code == 429:
                        raise ProviderDataError(
                            "Vendor rate limit reached (HTTP 429). Try again later."
                        )
                    raise ProviderDataError(f"Vendor request failed (HTTP {response.status_code}).")
        except (httpx.HTTPError, ValueError) as exc:
            if isinstance(exc, ProviderDataError):
                raise
            raise ProviderDataError("Vendor connection or JSON response failed.") from None
        raise AssertionError("Unreachable retry state")

    def _continuation(
        self, payload: object, kind: str, endpoint: httpx.URL
    ) -> tuple[str, str] | None:
        mapping = self.settings.data_provider_field_mapping.get(kind, {})
        cursor_param = mapping.get("_cursor_param", "cursor")
        page_param = mapping.get("_page_param", "page")
        cursor = _dig(payload, mapping.get("_next_cursor", "next_cursor"))
        if cursor not in (_MISSING, None, ""):
            return self._cursor(cursor_param, cursor)

        page = _dig(payload, mapping.get("_next_page", "next_page"))
        if page in (_MISSING, None, ""):
            return None
        if type(page) is int or (isinstance(page, str) and page.isascii() and page.isdigit()):
            return self._page_number(page_param, page)
        if not isinstance(page, str) or len(page) > 4096:
            raise ProviderDataError("Invalid next-page value.")

        # A next-page link can supply a token, but cannot change the destination or original query.
        candidate = endpoint.join(page)
        if candidate.copy_with(query=None) != endpoint:
            raise ProviderDataError("Next-page link points outside the configured endpoint.")
        tokens = [
            (key, value)
            for key, value in candidate.params.multi_items()
            if key in (page_param, cursor_param)
        ]
        if len(tokens) != 1:
            raise ProviderDataError("Next-page link must carry exactly one continuation token.")
        key, value = tokens[0]
        return self._page_number(key, value) if key == page_param else self._cursor(key, value)

    @staticmethod
    def _cursor(key: str, value: object) -> tuple[str, str]:
        if type(value) is int and 0 <= value < 2**63:
            return key, str(value)
        if isinstance(value, str) and value.strip() and len(value) <= 2048 and value.isprintable():
            return key, value
        raise ProviderDataError("Invalid cursor value.")

    @staticmethod
    def _page_number(key: str, value: int | str) -> tuple[str, str]:
        number = str(value)
        if len(number) <= 19 and number.isascii() and number.isdigit() and int(number) > 0:
            return key, str(int(number))
        raise ProviderDataError("Invalid next-page number.")

    def _pages[T](
        self,
        endpoint: httpx.URL,
        kind: str,
        params: dict[str, str | int],
        result: ProviderResult,
        parse: Callable[[object], T],
        *,
        post_url: str | None = None,
    ) -> Iterator[tuple[object, T]]:
        seen: set[tuple[str, str]] = set()
        query = params
        problem = f"page limit reached ({self.settings.data_provider_max_pages})"
        for index in range(self.settings.data_provider_max_pages):
            try:
                payload = self._get(endpoint, query)
                parsed = parse(payload)
            except ProviderDataError:
                if self._paused and post_url is not None:
                    problem = "vendor backoff halted remaining requests"
                    break
                if index == 0:
                    raise
                problem = "a later page could not be retrieved or validated"
                break
            yield payload, parsed
            try:
                continuation = self._continuation(payload, kind, endpoint)
            except (httpx.InvalidURL, ValueError):
                problem = "invalid continuation"
                break
            if continuation is None:
                return
            key, value = continuation
            if not key or key in params or continuation in seen:
                problem = "repeated or reserved continuation"
                break
            seen.add(continuation)
            query = {**params, key: value}

        source = (
            f"Vendor comments for {post_warning_label(post_url)}"
            if post_url is not None
            else "Vendor post search"
        )
        result.warnings.append(f"{source}: pagination stopped; {problem}.")
        if post_url is not None:
            result.comment_retrieval_unverified.add(post_url)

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
        result = ProviderResult(data_source="API")
        pages = self._pages(
            self.search_url, "posts", {"phrase": phrase, "limit": limit}, result, self._post_page
        )
        posts: dict[str, PostRecord] = {}
        for _, page in pages:
            for key, post in page:
                if key not in posts or posted_at_key(post) > posted_at_key(posts[key]):
                    posts[key] = post
        return select_posts(list(posts.values()), phrase, limit, result), result

    def _post_page(self, payload: object) -> list[tuple[str, PostRecord]]:
        rows = self._mapped(payload, "posts", set(PostRecord.model_fields) - {"phrase_match"})
        parsed = []
        for index, row in enumerate(rows):
            post = validate_record(PostRecord, row, f"posts[{index}]")
            try:
                key = normalize_url(post.url)
            except ValueError:
                raise ProviderDataError(f"posts[{index}].url: invalid post URL.") from None
            parsed.append((key, post))
        return parsed

    def _comment_page(self, post_url: str, payload: object) -> tuple[list[CommentRecord], int]:
        rows = self._mapped(payload, "comments", set(CommentRecord.model_fields))
        comments = []
        redactions = 0
        for index, row in enumerate(rows):
            if row.get("post_url") not in (None, post_url):
                raise ProviderDataError(f"comments[{index}].post_url: outside the requested post.")
            row["post_url"] = post_url
            comment, count = parse_comment(row, f"comments[{index}]")
            comments.append(comment)
            redactions += count
        return comments, redactions

    def fetch_comments(
        self, posts: Sequence[PostRecord]
    ) -> tuple[list[CommentRecord], ProviderResult]:
        self._require_configuration()
        result = ProviderResult(data_source="API")
        comments = []
        redactions = 0
        total_path = self.settings.data_provider_field_mapping.get("comments", {}).get("_total")
        for post in posts:
            params = {"post_url": post.url}
            if post.provider_ref:
                params["post_id"] = post.provider_ref
            pages = self._pages(
                self.comments_url,
                "comments",
                params,
                result,
                partial(self._comment_page, post.url),
                post_url=post.url,
            )
            reported = post.expected_comment_count
            count_issue = False
            for raw, (page_comments, page_redactions) in pages:
                if total_path is not None:
                    value = _dig(raw, total_path)
                    if value not in (_MISSING, None):
                        if type(value) is not int or not 0 <= value < 2**63:
                            count_issue = True
                        elif reported is None:
                            reported = value
                        elif reported != value:
                            count_issue = True
                comments.extend(page_comments)
                redactions += page_redactions
            if reported is not None:
                result.comment_counts_reported[post.url] = reported
            if count_issue:
                result.comment_retrieval_unverified.add(post.url)
                label = post_warning_label(post.url)
                result.warnings.append(f"{label}: vendor reported invalid or conflicting totals.")
        report_comments(posts, comments, redactions, result)
        return comments, result

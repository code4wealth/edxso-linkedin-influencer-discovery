import json
from datetime import UTC, datetime, timedelta, tzinfo
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.providers import api_provider
from app.providers.api_provider import ApiProvider
from app.providers.base import ProviderDataError, ProviderNotConfigured
from app.providers.common import match_phrase
from app.providers.supplied_provider import SuppliedProvider

pytestmark = pytest.mark.usefixtures("block_sockets")
PHRASE = "K12 B2B Sales"
URL = "https://example.invalid/post/fixture"


@pytest.fixture
def supplied() -> dict:
    return {
        "phrase": PHRASE,
        "posts": [{"url": URL, "author_name": "Fixture", "snippet": PHRASE}],
        "comments": [
            {
                "post_url": URL,
                "commenter_name": "Fixture",
                "comment_text": "Write to test@example.invalid",
            }
        ],
    }


def test_supplied_json_and_inline(supplied: dict, tmp_path: Path) -> None:
    file = tmp_path / "supplied.json"
    file.write_text(json.dumps(supplied), encoding="utf-8")
    for provider in (
        SuppliedProvider(supplied),
        SuppliedProvider(settings=Settings(supplied_file_path=file)),
    ):
        posts, result = provider.discover_posts(PHRASE)
        assert posts[0].url == URL and result.data_source == "SUPPLIED"
        comments, result = provider.fetch_comments(posts)
        assert comments[0].comment_text == "Write to"
        assert "Contact redactions: 1" in " ".join(result.warnings)


def test_supplied_errors_identify_rows(supplied: dict) -> None:
    supplied["comments"][0]["post_url"] = "https://example.invalid/other"
    with pytest.raises(ProviderDataError, match=r"comments\[0\]\.post_url"):
        SuppliedProvider(supplied).discover_posts(PHRASE)
    supplied["comments"] = []
    with pytest.raises(
        ProviderDataError, match="comments required; this tool never fetches comments itself"
    ):
        SuppliedProvider(supplied).discover_posts(PHRASE)


def test_supplied_csv_and_line_number(tmp_path: Path) -> None:
    (tmp_path / "posts.csv").write_text(
        f"url,author_name,snippet,posted_at\n{URL},Fixture,{PHRASE},\n"
    )
    path = tmp_path / "comments.csv"
    with pytest.raises(ProviderDataError, match="comments required; this tool never fetches"):
        SuppliedProvider(tmp_path).discover_posts(PHRASE)
    header = "post_url,commenter_name,comment_text,commented_at\n"
    path.write_text(header + f'{URL},Fixture,"one, two",\n')
    provider = SuppliedProvider(path)
    posts, _ = provider.discover_posts(PHRASE)
    assert provider.fetch_comments(posts)[0][0].comment_text == "one, two"
    path.write_text(header + f"{URL},Fixture,example,bad-date\n")
    with pytest.raises(ProviderDataError, match=r"comments.csv row 2\.commented_at"):
        SuppliedProvider(tmp_path).discover_posts(PHRASE)


@pytest.mark.parametrize(
    ("phrase", "snippet", "label"),
    [
        (PHRASE, f"Test post: {PHRASE}", "exact"),
        (PHRASE, "Test post: K-12 B2B Sales", "variant"),
        (PHRASE, "Test post: k–12 B2B sales", "variant"),
        ("K12 Sales", "Test post about #K12Sales", "tokens_all"),
        (PHRASE, "Test post about B2B strategy. #k12sales", "tokens_all"),
        ("K–12 B2B Sales", "Test post about sales for K-12 with vendors in B2B", "tokens_all"),
        (PHRASE, "Test post about #K–12Sales", "tokens_partial"),
        ("leadership in schools", "Test post on schools and leadership", "tokens_all"),
        ("school sales", "Test post about preschool sales", "tokens_partial"),
        ("coaching", "Test post about CoachingStaff", "none"),
        ("school sales", "Test post about preschool and wholesales", "none"),
    ],
)
def test_phrase_match_levels(phrase: str, snippet: str, label: str) -> None:
    assert match_phrase(phrase, snippet) == label


def test_supplied_limits_by_date_even_when_newest_post_does_not_match(supplied: dict) -> None:
    supplied["posts"].extend(
        [
            {
                "url": URL + "/new",
                "author_name": "Fixture",
                "snippet": "K-12 B2B sales",
                "posted_at": "2025-01-01",
            },
            {
                "url": URL + "/unmatched",
                "author_name": "Fixture",
                "snippet": "Other",
                "posted_at": "2025-02-01",
            },
        ]
    )
    provider = SuppliedProvider(supplied, settings=Settings(posts_per_run=1))
    posts, result = provider.discover_posts(PHRASE)
    assert [(post.url, post.phrase_match) for post in posts] == [(URL + "/unmatched", "none")]
    assert any("phrase_match=none" in warning for warning in result.warnings)
    assert any("most recent" in warning for warning in result.warnings)


def api_settings(**kwargs: object) -> Settings:
    return Settings(
        _env_file=None,
        **{
            "data_provider_base_url": "https://vendor.example.invalid/v1",
            "data_provider_api_key": "fixture-key",
            **kwargs,
        },
    )


def test_api_disabled_without_key() -> None:
    provider = ApiProvider(api_settings(data_provider_api_key=""))
    assert not provider.is_configured()
    with pytest.raises(ProviderNotConfigured, match="DATA_PROVIDER_API_KEY"):
        provider.discover_posts(PHRASE)


@pytest.mark.parametrize("host", ["linkedin.com", "MaIl.LinkedIn.CoM.", "media.licdn.com"])
def test_api_blocks_linkedin_hosts(host: str) -> None:
    with pytest.raises(ProviderDataError, match="prohibited"):
        ApiProvider(api_settings(data_provider_base_url=f"https://{host}"))


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_api_allows_http_for_localhost(host: str) -> None:
    provider = ApiProvider(api_settings(data_provider_base_url=f"http://{host}:8765/v1"))

    assert provider.is_configured()
    assert provider.search_url.scheme == "http" and provider.search_url.host == host


@pytest.mark.parametrize("host", ["vendor.example.invalid", "localhost.example.invalid", "[::1]"])
def test_api_rejects_other_http_hosts(host: str) -> None:
    with pytest.raises(ProviderDataError, match="require HTTPS"):
        ApiProvider(api_settings(data_provider_base_url=f"http://{host}/v1"))


def test_api_mapping_and_sanitizer() -> None:
    partial_url = URL + "/partial"

    def vendor(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fixture-key"
        if request.url.path == "/v1/posts/search":
            assert request.url.params["phrase"] == PHRASE
            return httpx.Response(
                200,
                json={
                    "data": {
                        "items": [
                            {
                                "permalink": partial_url,
                                "by": {"name": "Test Persona B"},
                                "text": "#K12Sales",
                                "date": "2025-01-01",
                            },
                            {
                                "permalink": URL,
                                "by": {"name": "Test Persona A"},
                                "text": "Other",
                                "date": "2025-02-01",
                            },
                        ]
                    }
                },
            )
        assert request.url.path == "/v1/comments"
        if request.url.params["post_url"] == partial_url:
            return httpx.Response(200, json={"items": []})
        assert request.url.params["post_url"] == URL
        return httpx.Response(
            200, json={"items": [{"by": "Test Persona C", "text": "Call 555-0100"}]}
        )

    provider = ApiProvider(
        api_settings(
            data_provider_field_mapping={
                "posts": {
                    "_items": "data.items",
                    "url": "permalink",
                    "author_name": "by.name",
                    "snippet": "text",
                    "posted_at": "date",
                },
                "comments": {"_items": "items", "commenter_name": "by", "comment_text": "text"},
            }
        ),
        transport=httpx.MockTransport(vendor),
    )
    posts, result = provider.discover_posts(PHRASE)
    assert result.data_source == "API"
    assert [(post.url, post.phrase_match) for post in posts] == [
        (URL, "none"),
        (partial_url, "tokens_partial"),
    ]
    assert any("phrase_match=none" in warning for warning in result.warnings)
    assert any("phrase_match=tokens_partial" in warning for warning in result.warnings)
    newest, _ = provider.discover_posts(PHRASE, limit=1)
    assert [post.url for post in newest] == [URL]
    comments, result = provider.fetch_comments(posts)
    assert [(row.post_url, row.comment_text) for row in comments] == [(URL, "Call")]
    assert "Contact redactions: 1" in " ".join(result.warnings)


def test_api_429_retries_are_bounded_and_never_redirect() -> None:
    waits: list[float] = []
    calls = 0

    def rate_limit(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "7"})

    provider = ApiProvider(
        api_settings(), transport=httpx.MockTransport(rate_limit), wait=waits.append
    )
    with pytest.raises(ProviderDataError, match="429"):
        provider.discover_posts(PHRASE)
    assert calls == 3 and waits == [7, 7]
    provider = ApiProvider(
        api_settings(),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(302, headers={"Location": "https://linkedin.com/"})
        ),
    )
    with pytest.raises(ProviderDataError, match="302"):
        provider.discover_posts(PHRASE)


def test_api_paginates_search_and_comments_using_the_configured_endpoint() -> None:
    calls = []
    waits = []
    newer = URL + "/new"

    def vendor(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append((request.url.path, params))
        assert request.url.host == "vendor.example.invalid"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        if request.url.path.endswith("/search"):
            if params.get("after") == "opaque search token":
                return httpx.Response(
                    200,
                    json={
                        "posts": [
                            {
                                "url": newer,
                                "author_name": "Synthetic Author",
                                "snippet": PHRASE,
                                "posted_at": "2025-02-01",
                                "provider_ref": "fixture-post",
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "posts": [
                        {
                            "url": URL,
                            "author_name": "Synthetic Author",
                            "snippet": PHRASE,
                            "posted_at": "2025-01-01",
                        }
                    ],
                    "paging": {"after": "opaque search token"},
                },
            )
        assert params["post_url"] == newer and params["post_id"] == "fixture-post"
        if params.get("page") == "3" and not waits:
            return httpx.Response(429, headers={"Retry-After": "4"})
        payload = {
            "comments": [{"commenter_name": "Synthetic Commenter", "comment_text": "Fixture"}],
            "meta": {"count": 3},
        }
        if "page" not in params:
            payload["next_page"] = 2
        elif params["page"] == "2":
            payload["next_page"] = "?page=3&post_id=ignored"
        return httpx.Response(200, json=payload)

    provider = ApiProvider(
        api_settings(
            data_provider_field_mapping={
                "posts": {"_next_cursor": "paging.after", "_cursor_param": "after"},
                "comments": {"_total": "meta.count"},
            }
        ),
        transport=httpx.MockTransport(vendor),
        wait=waits.append,
    )
    posts, _ = provider.discover_posts(PHRASE, limit=1)
    assert [post.url for post in posts] == [newer]
    comments, result = provider.fetch_comments(posts)
    assert len(comments) == 3 and {comment.post_url for comment in comments} == {newer}
    assert result.comment_counts_reported == {newer: 3}
    assert not result.comment_retrieval_unverified and waits == [4]
    assert calls == [
        ("/v1/posts/search", {"phrase": PHRASE, "limit": "1"}),
        ("/v1/posts/search", {"phrase": PHRASE, "limit": "1", "after": "opaque search token"}),
        *(
            ("/v1/comments", {"post_url": newer, "post_id": "fixture-post", **query})
            for query in ({}, {"page": "2"}, {"page": "3"}, {"page": "3"})
        ),
    ]


@pytest.mark.parametrize(
    ("continuation", "cap", "problem", "calls"),
    [
        ({"next_cursor": "more"}, 1, "page limit reached", 1),
        ({"next_cursor": "same"}, 10, "repeated or reserved", 2),
        (
            {"next_page": "https://other.example.invalid/v1/comments?page=2"},
            10,
            "invalid continuation",
            1,
        ),
        ({"next_page": "/v1/other?page=2"}, 10, "invalid continuation", 1),
        ({"next_page": "?page=2&cursor=more"}, 10, "invalid continuation", 1),
    ],
)
def test_api_stops_unsafe_or_unbounded_continuations(
    continuation: dict, cap: int, problem: str, calls: int
) -> None:
    requests = []

    def vendor(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "posts": [
                        {"url": URL, "author_name": "Synthetic Author", "snippet": PHRASE},
                    ]
                },
            )
        assert request.url.host == "vendor.example.invalid" and request.url.path == "/v1/comments"
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "comments": [{"commenter_name": "Synthetic Commenter", "comment_text": "Fixture"}],
                **continuation,
            },
        )

    provider = ApiProvider(
        api_settings(data_provider_max_pages=cap), transport=httpx.MockTransport(vendor)
    )
    posts, _ = provider.discover_posts(PHRASE)
    comments, result = provider.fetch_comments(posts)
    assert len(comments) == len(requests) == calls
    assert result.comment_retrieval_unverified == {URL}
    assert any(problem in warning for warning in result.warnings)
    assert any("completeness unverified" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    ("header", "attempts", "waits"),
    [("61", 1, []), ("invalid", 3, [1, 2]), ("31", 2, [31])],
)
def test_api_503_backoff_respects_retry_budget(
    header: str, attempts: int, waits: list[float]
) -> None:
    requested = []
    observed_waits = []

    def busy(request: httpx.Request) -> httpx.Response:
        requested.append(request)
        return httpx.Response(503, headers={"Retry-After": header})

    provider = ApiProvider(
        api_settings(), transport=httpx.MockTransport(busy), wait=observed_waits.append
    )
    with pytest.raises(ProviderDataError, match="503"):
        provider.discover_posts(PHRASE)
    assert len(requested) == attempts and observed_waits == waits


def test_http_date_backoff_halts_later_vendor_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return now.astimezone(tz)

    monkeypatch.setattr(api_provider, "datetime", FixedClock)
    requested = []
    waits = []
    other = URL + "/second"

    def vendor(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "posts": [
                        {"url": url, "author_name": "Synthetic Author", "snippet": PHRASE}
                        for url in (URL, other)
                    ]
                },
            )
        params = request.url.params
        requested.append(params["post_url"])
        if "cursor" in params:
            delay = 80 if waits else 4
            retry_at = format_datetime(now + timedelta(seconds=delay), usegmt=True)
            return httpx.Response(429, headers={"Retry-After": retry_at})
        return httpx.Response(
            200,
            json={
                "comments": [{"commenter_name": "Synthetic Commenter", "comment_text": "Fixture"}],
                "next_cursor": "next",
            },
        )

    provider = ApiProvider(api_settings(), transport=httpx.MockTransport(vendor), wait=waits.append)
    posts, _ = provider.discover_posts(PHRASE, limit=2)
    comments, result = provider.fetch_comments(posts)
    assert [comment.post_url for comment in comments] == [URL]
    assert requested == [URL, URL, URL] and waits == [4]
    assert result.comment_retrieval_unverified == {URL, other}
    assert all("backoff halted" in warning for warning in result.warnings[:2])


def test_search_deduplicates_overlapping_pages_before_selecting_posts() -> None:
    canonical = {"url": URL, "author_name": "Synthetic A", "snippet": PHRASE}
    distinct = {"url": URL + "/distinct", "author_name": "Synthetic B", "snippet": PHRASE}

    def vendor(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("page"):
            return httpx.Response(
                200, json={"posts": [{**canonical, "url": URL + "?source=fixture"}, distinct]}
            )
        return httpx.Response(200, json={"posts": [canonical], "next_page": 2})

    provider = ApiProvider(api_settings(), transport=httpx.MockTransport(vendor))
    posts, result = provider.discover_posts(PHRASE, limit=2)
    assert [post.url for post in posts] == [URL, distinct["url"]]
    assert not result.warnings


def test_invalid_later_page_keeps_comments_and_baseline_total() -> None:
    post_url = URL + "?contact=fixture%40example.invalid"

    def vendor(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "posts": [{"url": post_url, "author_name": "Synthetic A", "snippet": PHRASE}]
                },
            )
        if request.url.params.get("cursor") == "last":
            return httpx.Response(200, json={"comments": [{"comment_text": "missing name"}]})
        return httpx.Response(
            200,
            json={
                "comments": [{"commenter_name": "Synthetic B", "comment_text": "Fixture"}],
                "total": 1 if not request.url.params.get("cursor") else 4,
                "next_cursor": "last" if request.url.params.get("cursor") else "next",
            },
        )

    provider = ApiProvider(
        api_settings(data_provider_field_mapping={"comments": {"_total": "total"}}),
        transport=httpx.MockTransport(vendor),
    )
    posts, _ = provider.discover_posts(PHRASE, limit=1)
    comments, result = provider.fetch_comments(posts)
    assert len(comments) == 2 and result.comment_counts_reported == {post_url: 1}
    assert result.comment_retrieval_unverified == {post_url}
    assert any("could not be retrieved or validated" in warning for warning in result.warnings)
    assert any("conflicting totals" in warning for warning in result.warnings)
    assert all("contact=" not in warning for warning in result.warnings)

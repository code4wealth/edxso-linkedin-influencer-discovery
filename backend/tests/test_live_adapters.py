import json
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.providers.api_provider import ApiProvider
from app.providers.base import ProviderDataError, ProviderNotConfigured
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


def test_supplied_limits_to_recent_matching_posts(supplied: dict) -> None:
    supplied["posts"].extend(
        [
            {
                "url": URL + "/new",
                "author_name": "Fixture",
                "snippet": "K-12 B2B sales",
                "posted_at": "2025-01-01",
            },
            {"url": URL + "/unmatched", "author_name": "Fixture", "snippet": "Other"},
        ]
    )
    provider = SuppliedProvider(supplied, settings=Settings(posts_per_run=1))
    posts, result = provider.discover_posts(PHRASE)
    assert [(post.url, post.phrase_match) for post in posts] == [(URL + "/new", "variant")]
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


def test_api_mapping_and_sanitizer() -> None:
    def vendor(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fixture-key"
        if request.url.path == "/v1/posts/search":
            assert request.url.params["phrase"] == PHRASE
            return httpx.Response(
                200,
                json={
                    "data": {
                        "items": [{"permalink": URL, "by": {"name": "Fixture"}, "text": PHRASE}]
                    }
                },
            )
        assert request.url.path == "/v1/comments" and request.url.params["post_url"] == URL
        return httpx.Response(200, json={"items": [{"by": "Fixture", "text": "Call 555-0100"}]})

    provider = ApiProvider(
        api_settings(
            data_provider_field_mapping={
                "posts": {
                    "_items": "data.items",
                    "url": "permalink",
                    "author_name": "by.name",
                    "snippet": "text",
                },
                "comments": {"_items": "items", "commenter_name": "by", "comment_text": "text"},
            }
        ),
        transport=httpx.MockTransport(vendor),
    )
    posts, result = provider.discover_posts(PHRASE)
    assert result.data_source == "API"
    comments, result = provider.fetch_comments(posts)
    assert [(row.post_url, row.comment_text) for row in comments] == [(URL, "Call")]
    assert "Contact redactions: 1" in " ".join(result.warnings)


def test_api_429_waits_once_and_never_redirects() -> None:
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
    assert calls == 2 and waits == [7]
    provider = ApiProvider(
        api_settings(),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(302, headers={"Location": "https://linkedin.com/"})
        ),
    )
    with pytest.raises(ProviderDataError, match="302"):
        provider.discover_posts(PHRASE)

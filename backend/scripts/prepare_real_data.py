"""Prepare private supplied JSON offline. From backend: python -m scripts.prepare_real_data."""

import argparse
import json
import re
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import SplitResult, unquote, urlsplit, urlunsplit

from app.config import PROJECT_ROOT
from app.pipeline.dedupe import identity_for
from app.pipeline.discovery import utc_timestamp
from app.providers.base import ProviderDataError, contains_contacts, redact_contact_details
from app.providers.common import validate_record
from app.schemas.provider import COMMENT_TEXT_LIMIT, POST_SNIPPET_LIMIT, CommentRecord, PostRecord

PRIVATE_DIR = PROJECT_ROOT / "real-data"
_MARKDOWN_LINK = re.compile(r"\[[^\]\r\n]+\]\((\S+)\)")
_PROFILE_HOST = re.compile(r"(?:(?:www|[a-z]{2})\.)?linkedin\.com")
_PROFILE_PATH = re.compile(r"/in/([^/]+)/?")
_TEXT_LIMITS = {"snippet": POST_SNIPPET_LIMIT, "comment_text": COMMENT_TEXT_LIMIT}


def _http_url(value: object, location: str) -> tuple[str, SplitResult]:
    if isinstance(value, str):
        url = value.strip()
        if match := _MARKDOWN_LINK.fullmatch(url):
            url = match[1]
        try:
            parts = urlsplit(url)
            if (
                parts.scheme in {"http", "https"}
                and parts.hostname
                and parts.username is None
                and not any(char.isspace() or ord(char) < 32 or char == "\\" for char in url)
            ):
                return url, parts
        except ValueError:
            pass
    raise ProviderDataError(f"{location}: expected an absolute HTTP(S) URL without credentials.")


def _post_url(value: object, location: str) -> str:
    url, _ = _http_url(value, location)
    if contains_contacts(unquote(url), identifier=True):
        raise ProviderDataError(f"{location}: URL contains contact information.")
    return url


def _profile_url(value: object, location: str) -> str:
    _, parts = _http_url(value, location)
    match = _PROFILE_PATH.fullmatch(parts.path)
    if _PROFILE_HOST.fullmatch(parts.netloc.lower()) and match:
        slug = unquote(match[1])
        if re.fullmatch(r"[^/\\\s\x00-\x1f]+", slug) and not contains_contacts(
            slug, identifier=True
        ):
            return urlunsplit(("https", "www.linkedin.com", f"/in/{match[1]}", "", ""))
    raise ProviderDataError(f"{location}: expected a LinkedIn /in/ profile URL.")


def _clean_text(row: dict[str, object], fields: tuple[str, ...], counts: dict[str, int]) -> None:
    for field in fields:
        value = row.get(field)
        if isinstance(value, str):
            value = "".join(
                " " if char.isspace() else char
                for char in value
                if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf"}
            )
            text, emails, phones = redact_contact_details(value)
            row[field] = " ".join(text.split())[: _TEXT_LIMITS.get(field)].rstrip()
            counts["emails_removed"] += emails
            counts["phones_removed"] += phones


def _rows(payload: dict[str, object], key: str) -> list[dict[str, object]]:
    rows = payload.get(key)
    if not isinstance(rows, list) or not rows:
        raise ProviderDataError(f"{key}: expected a non-empty array.")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ProviderDataError(f"{key}[{index}]: expected an object.")
    return [dict(row) for row in rows]


def prepare_dataset(raw: object) -> tuple[dict[str, object], dict[str, int]]:
    if not isinstance(raw, dict):
        raise ProviderDataError("Expected a supplied dataset object.")
    posts = _rows(raw, "posts")
    comments = _rows(raw, "comments")
    counts = {
        "posts": len(posts),
        "comments": len(comments),
        "unique_commenters": 0,
        "missing_profile_urls": 0,
        "null_post_urls": sum(row.get("url") is None for row in posts),
        "null_post_dates": sum(row.get("posted_at") is None for row in posts),
        "null_comment_post_urls": sum(row.get("post_url") is None for row in comments),
        "comments_before_post": 0,
        "emails_removed": 0,
        "phones_removed": 0,
    }
    if counts["null_post_urls"] or counts["null_comment_post_urls"]:
        raise ProviderDataError(
            "Cannot write supplied JSON with missing required links "
            f"({counts['null_post_urls']} null post URLs, "
            f"{counts['null_comment_post_urls']} null comment post URLs)."
        )

    prepared = {"phrase": raw.get("phrase"), "posts": posts, "comments": comments}
    if "data_source" in raw:
        if raw["data_source"] not in ("SUPPLIED", "API", "LABELED_TEST_DATASET", None):
            raise ProviderDataError("data_source: unrecognized source label.")
        prepared["data_source"] = raw["data_source"]
    _clean_text(prepared, ("phrase",), counts)
    if not isinstance(prepared.get("phrase"), str) or not prepared["phrase"]:
        raise ProviderDataError("phrase: expected a non-empty string.")

    known: dict[str, PostRecord] = {}
    for index, row in enumerate(posts):
        location = f"posts[{index}]"
        row["url"] = _post_url(row["url"], f"{location}.url")
        _clean_text(row, ("author_name", "author_headline", "snippet"), counts)
        post = validate_record(PostRecord, row, location)
        if post.url in known:
            raise ProviderDataError(f"{location}.url: duplicate post URL.")
        known[post.url] = post

    identities = set()
    for index, row in enumerate(comments):
        location = f"comments[{index}]"
        row["post_url"] = _post_url(row["post_url"], f"{location}.post_url")
        profile = row.get("commenter_profile_url")
        if isinstance(profile, str) and not profile.strip():
            row["commenter_profile_url"] = profile = None
        if profile is not None:
            row["commenter_profile_url"] = _profile_url(
                profile, f"{location}.commenter_profile_url"
            )
        _clean_text(row, ("commenter_name", "headline", "comment_text"), counts)
        comment = validate_record(CommentRecord, row, location)
        post = known.get(comment.post_url)
        if post is None:
            raise ProviderDataError(f"{location}.post_url: no matching supplied post.")
        identities.add(identity_for(comment).key)
        counts["missing_profile_urls"] += comment.commenter_profile_url is None
        posted_at = utc_timestamp(post.posted_at)
        commented_at = utc_timestamp(comment.commented_at)
        if posted_at is not None and commented_at is not None and commented_at < posted_at:
            row["commented_at"] = None
            counts["comments_before_post"] += 1

    counts["unique_commenters"] = len(identities)
    return prepared, counts


def prepare_file(source: Path, output: Path) -> dict[str, int]:
    if source.resolve() == output.resolve():
        raise ProviderDataError("Source and output must be different files.")
    try:
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise ProviderDataError("Unable to read source JSON.") from None
    prepared, counts = prepare_dataset(raw)
    temporary = None
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            dir=output.parent, encoding="utf-8", newline="\n", mode="w", delete=False
        ) as file:
            temporary = Path(file.name)
            json.dump(prepared, file, ensure_ascii=False, indent=2)
            file.write("\n")
        temporary.replace(output)
    except (OSError, UnicodeError):
        raise ProviderDataError("Unable to write prepared JSON.") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=PRIVATE_DIR / "k12_b2b_sales_completed.json")
    parser.add_argument("--output", type=Path, default=PRIVATE_DIR / "k12_b2b_sales.json")
    args = parser.parse_args()
    try:
        counts = prepare_file(args.input, args.output)
    except ProviderDataError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()

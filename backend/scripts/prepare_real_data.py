"""Prepare private supplied JSON offline. From backend: python -m scripts.prepare_real_data."""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict
from urllib.parse import SplitResult, unquote, urlsplit, urlunsplit

from app.config import PROJECT_ROOT
from app.pipeline.dedupe import group_commenters
from app.pipeline.discovery import utc_timestamp
from app.providers.base import ProviderDataError, contains_contacts, redact_contact_details
from app.providers.common import validate_record
from app.schemas.provider import (
    COMMENT_TEXT_LIMIT,
    POST_SNIPPET_LIMIT,
    PROFILE_FACT_FIELDS,
    CommentRecord,
    PostRecord,
)

PRIVATE_DIR = PROJECT_ROOT / "real-data"
_MARKDOWN_LINK = re.compile(r"\[[^\]\r\n]+\]\((\S+)\)")
_PROFILE_HOST = re.compile(r"(?:(?:www|[a-z]{2})\.)?linkedin\.com")
_PROFILE_PATH = re.compile(r"/in/([^/]+)/?")
_TEXT_LIMITS = {"snippet": POST_SNIPPET_LIMIT, "comment_text": COMMENT_TEXT_LIMIT}


class PostCount(TypedDict):
    post: int
    retrieved: int
    reported: int | None
    gap: int | None  # Reported minus retrieved; negative means excess.


type PreparationSummary = dict[str, int | list[PostCount]]
type ReportedTotals = Sequence[int] | Mapping[str, int]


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


def _matching_url(value: object) -> str | None:
    try:
        return _post_url(value, "post link")
    except ProviderDataError:
        return None


def _select_rows(
    posts: list[dict[str, object]],
    comments: list[dict[str, object]],
    selected_urls: Sequence[str],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    urls = [_post_url(url, f"selection[{index}]") for index, url in enumerate(selected_urls)]
    if not urls or len(set(urls)) != len(urls):
        raise ProviderDataError("Selection requires one or more distinct post URLs.")

    wanted = set(urls)
    matching_posts = {}
    for row in posts:
        url = _matching_url(row.get("url"))
        if url is not None and url in wanted:
            if url in matching_posts:
                raise ProviderDataError("A selected post URL occurs more than once in the source.")
            matching_posts[url] = row
    missing = [str(index) for index, url in enumerate(urls, start=1) if url not in matching_posts]
    if missing:
        raise ProviderDataError(f"Selected post numbers missing from source: {', '.join(missing)}.")

    matching_comments = [row for row in comments if _matching_url(row.get("post_url")) in wanted]
    if not matching_comments:
        raise ProviderDataError("No comments link to the selected posts.")
    return [matching_posts[url] for url in urls], matching_comments


def _apply_reported_totals(posts: list[dict[str, object]], totals: ReportedTotals) -> None:
    if isinstance(totals, Mapping):
        urls = [_post_url(row.get("url"), f"posts[{index}].url") for index, row in enumerate(posts)]
        if set(totals) != set(urls):
            raise ProviderDataError("Reported totals must cover exactly the prepared post URLs.")
        totals = [totals[url] for url in urls]
    if len(totals) != len(posts):
        raise ProviderDataError("Provide one reported comment total per post, in file order.")
    if any(type(total) is not int or total < 0 for total in totals):
        raise ProviderDataError("Reported comment totals must be non-negative integers.")
    for row, total in zip(posts, totals, strict=True):
        row.pop("expected_comment_count", None)
        row["comment_count_reported"] = total


def prepare_dataset(
    raw: object,
    *,
    reported_totals: ReportedTotals | None = None,
    selected_urls: Sequence[str] | None = None,
    drop_comment_dates: bool = False,
) -> tuple[dict[str, object], PreparationSummary]:
    if not isinstance(raw, dict):
        raise ProviderDataError("Expected a supplied dataset object.")
    posts = _rows(raw, "posts")
    comments = _rows(raw, "comments")
    if selected_urls is not None:
        posts, comments = _select_rows(posts, comments, selected_urls)
    counts = {
        "posts": len(posts),
        "comments": len(comments),
        "unique_commenters": 0,
        "missing_profile_urls": 0,
        "null_post_urls": sum(row.get("url") is None for row in posts),
        "null_post_dates": sum(row.get("posted_at") is None for row in posts),
        "null_comment_post_urls": sum(row.get("post_url") is None for row in comments),
        "comments_before_post": 0,
        "comment_dates_dropped": 0,
        "emails_removed": 0,
        "phones_removed": 0,
    }
    if counts["null_post_urls"] or counts["null_comment_post_urls"]:
        raise ProviderDataError(
            "Cannot write supplied JSON with missing required links "
            f"({counts['null_post_urls']} null post URLs, "
            f"{counts['null_comment_post_urls']} null comment post URLs)."
        )
    if reported_totals is not None:
        _apply_reported_totals(posts, reported_totals)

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

    observations: list[CommentRecord] = []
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
        _clean_text(
            row, ("commenter_name", "headline", "comment_text", *PROFILE_FACT_FIELDS), counts
        )
        if drop_comment_dates:
            counts["comment_dates_dropped"] += row.get("commented_at") is not None
            row["commented_at"] = None
        comment = validate_record(CommentRecord, row, location)
        post = known.get(comment.post_url)
        if post is None:
            raise ProviderDataError(f"{location}.post_url: no matching supplied post.")
        observations.append(comment)
        for field in PROFILE_FACT_FIELDS:
            row[field] = getattr(comment, field)
        counts["missing_profile_urls"] += comment.commenter_profile_url is None
        posted_at = utc_timestamp(post.posted_at)
        commented_at = utc_timestamp(comment.commented_at)
        if posted_at is not None and commented_at is not None and commented_at < posted_at:
            row["commented_at"] = None
            counts["comments_before_post"] += 1

    counts["unique_commenters"] = len(group_commenters(observations))
    retrieved = Counter(comment.post_url for comment in observations)
    post_counts: list[PostCount] = []
    for index, post in enumerate(known.values(), start=1):
        observed = retrieved[post.url]
        reported = post.expected_comment_count
        post_counts.append(
            {
                "post": index,
                "retrieved": observed,
                "reported": reported,
                "gap": reported - observed if reported is not None else None,
            }
        )
    return prepared, {**counts, "post_comment_counts": post_counts}


def _read_json(path: Path, label: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ProviderDataError(
            f"{label}: invalid JSON at line {exc.lineno}, column {exc.colno}."
        ) from None
    except (OSError, UnicodeError):
        raise ProviderDataError(f"Unable to read {label} JSON.") from None


def prepare_file(
    source: Path,
    output: Path,
    *,
    reported_totals: ReportedTotals | None = None,
    selected_urls: Sequence[str] | None = None,
    drop_comment_dates: bool = False,
) -> PreparationSummary:
    if source.resolve() == output.resolve():
        raise ProviderDataError("Source and output must be different files.")
    prepared, counts = prepare_dataset(
        _read_json(source, "source"),
        reported_totals=reported_totals,
        selected_urls=selected_urls,
        drop_comment_dates=drop_comment_dates,
    )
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
    parser.add_argument("--select", type=Path, help="JSON array of post URLs in selection order.")
    parser.add_argument(
        "--drop-comment-dates", action="store_true", help="Clear comment dates; keep post dates."
    )
    totals_group = parser.add_mutually_exclusive_group()
    totals_group.add_argument(
        "--reported-totals",
        nargs="+",
        type=int,
        metavar="COUNT",
        help="One reported total per post in file order. Gap = reported minus retrieved.",
    )
    totals_group.add_argument(
        "--reported-totals-file",
        type=Path,
        help="JSON object mapping post URLs to reported totals.",
    )
    args = parser.parse_args()
    try:
        for path in (args.select, args.reported_totals_file):
            if path is not None and path.resolve() == args.output.resolve():
                raise ProviderDataError("Configuration inputs and output must be different files.")
        selected_urls = None
        if args.select is not None:
            selected_urls = _read_json(args.select, "selection")
            if not isinstance(selected_urls, list):
                raise ProviderDataError("Selection must be a JSON array of post URLs.")
        reported_totals = args.reported_totals
        if args.reported_totals_file is not None:
            reported_totals = _read_json(args.reported_totals_file, "reported totals")
            if not isinstance(reported_totals, dict):
                raise ProviderDataError("Reported totals must be a JSON object keyed by post URL.")
        counts = prepare_file(
            args.input,
            args.output,
            reported_totals=reported_totals,
            selected_urls=selected_urls,
            drop_comment_dates=args.drop_comment_dates,
        )
    except ProviderDataError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(counts, indent=2))
    post_counts = counts["post_comment_counts"]
    if isinstance(post_counts, list) and any(row["reported"] is not None for row in post_counts):
        gaps = [str(row["post"]) for row in post_counts if row["gap"]]
        if gaps:
            print(f"Comment count gaps on posts: {', '.join(gaps)}.", file=sys.stderr)
        print("LinkedIn may count replies differently from top-level comments.", file=sys.stderr)


if __name__ == "__main__":
    main()

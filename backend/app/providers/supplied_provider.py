import csv
import json
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path

from app.config import Settings, get_settings
from app.providers.base import DataProvider, ProviderDataError, ProviderNotConfigured
from app.providers.common import parse_comment, report_comments, select_posts, validate_record
from app.schemas.provider import CommentRecord, PostRecord, ProviderResult

type Row = tuple[str, object]
_COMMENTS_REQUIRED = "comments required; this tool never fetches comments itself"
_TEST_DATA_IN_SUPPLIED = "Labeled synthetic data must use test mode."
_REPLY_COUNT_WARNING = "LinkedIn may count replies differently from top-level comments."


def _csv_rows(path: Path) -> list[Row]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            headers = reader.fieldnames
            if not headers or len(set(headers)) != len(headers):
                raise ProviderDataError(f"{path.name}: missing or duplicate column headers.")
            rows = []
            while True:
                location = f"{path.name} row {reader.line_num + 1}"
                try:
                    row = next(reader)
                except StopIteration:
                    return rows
                except csv.Error:
                    raise ProviderDataError(f"{location}: malformed CSV.") from None
                if None in row or None in row.values():
                    raise ProviderDataError(f"{location}: incorrect column count.")
                for field in (
                    "posted_at",
                    "expected_comment_count",
                    "comment_count_reported",
                    "commented_at",
                    "headline",
                ):
                    if row.get(field) == "":
                        row[field] = None
                rows.append((location, row))
    except FileNotFoundError:
        if path.name == "comments.csv":
            raise ProviderDataError(_COMMENTS_REQUIRED) from None
        raise ProviderDataError(f"{path.name}: unable to read CSV.") from None
    except (OSError, UnicodeError, csv.Error):
        raise ProviderDataError(f"{path.name}: unable to read CSV.") from None


class SuppliedProvider(DataProvider):
    name = "supplied"

    def __init__(
        self,
        source: Path | str | dict[str, object] | None = None,
        *,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.source = Path(source) if isinstance(source, str) else source
        if self.source is None:
            self.source = self.settings.supplied_file_path

    def is_configured(self) -> bool:
        return isinstance(self.source, dict) or (
            isinstance(self.source, Path) and self.source.exists()
        )

    def _read(self) -> tuple[list[Row], list[Row]]:
        source = self.source
        if not self.is_configured():
            raise ProviderNotConfigured("Provide supplied data or set SUPPLIED_FILE_PATH.")
        if isinstance(source, Path) and (source.is_dir() or source.suffix.lower() == ".csv"):
            folder = source if source.is_dir() else source.parent
            return _csv_rows(folder / "posts.csv"), _csv_rows(folder / "comments.csv")
        if isinstance(source, Path):
            try:
                source = json.loads(source.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                raise ProviderDataError(f"Invalid supplied JSON at line {exc.lineno}.") from None
            except (OSError, UnicodeError):
                raise ProviderDataError("Unable to read supplied JSON.") from None
        if not isinstance(source, dict) or not isinstance(source.get("posts"), list):
            raise ProviderDataError("Supplied data requires a posts array.")
        if source.get("data_source") == "LABELED_TEST_DATASET":
            raise ProviderDataError(_TEST_DATA_IN_SUPPLIED)
        if not isinstance(source.get("comments"), list) or not source["comments"]:
            raise ProviderDataError(_COMMENTS_REQUIRED)
        if not isinstance(source.get("phrase"), str) or not source["phrase"].strip():
            raise ProviderDataError("phrase: expected a non-empty string.")
        return (
            [(f"posts[{index}]", row) for index, row in enumerate(source["posts"])],
            [(f"comments[{index}]", row) for index, row in enumerate(source["comments"])],
        )

    @cached_property
    def _records(self) -> tuple[list[PostRecord], list[tuple[CommentRecord, int]]]:
        post_rows, comment_rows = self._read()
        if not comment_rows:
            raise ProviderDataError(_COMMENTS_REQUIRED)
        posts = []
        known = set()
        for location, raw in post_rows:
            post = validate_record(PostRecord, raw, location)
            if post.data_source == "LABELED_TEST_DATASET":
                raise ProviderDataError(_TEST_DATA_IN_SUPPLIED)
            if post.url in known:
                raise ProviderDataError(f"{location}.url: duplicate post URL.")
            known.add(post.url)
            posts.append(post)
        comments = []
        for location, raw in comment_rows:
            if not isinstance(raw, dict):
                raise ProviderDataError(f"{location}: expected a comment object.")
            comment, count = parse_comment(raw, location)
            if comment.data_source == "LABELED_TEST_DATASET":
                raise ProviderDataError(_TEST_DATA_IN_SUPPLIED)
            if comment.post_url not in known:
                raise ProviderDataError(f"{location}.post_url: no matching supplied post.")
            comments.append((comment, count))
        return posts, comments

    def discover_posts(
        self, phrase: str, limit: int | None = None
    ) -> tuple[list[PostRecord], ProviderResult]:
        result = ProviderResult(data_source="SUPPLIED")
        maximum = self.settings.posts_per_run if limit is None else limit
        return select_posts(self._records[0], phrase, maximum, result), result

    def fetch_comments(
        self, posts: Sequence[PostRecord]
    ) -> tuple[list[CommentRecord], ProviderResult]:
        known, records = self._records
        selected = {post.url for post in posts}
        if selected - {post.url for post in known}:
            raise ProviderDataError("Requested post URL is not in the supplied data.")
        matching = [(comment, count) for comment, count in records if comment.post_url in selected]
        comments = [comment for comment, _ in matching]
        result = ProviderResult(data_source="SUPPLIED")
        report_comments(posts, comments, sum(count for _, count in matching), result)
        if any(post.expected_comment_count is not None for post in posts):
            result.warnings.append(_REPLY_COUNT_WARNING)
        return comments, result

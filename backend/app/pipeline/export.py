import csv
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from io import StringIO
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import database_has_contacts
from app.db.models import Commenter, Post, PostCommentLink, Run
from app.schemas.results import commenter_view, iso_utc, post_view, run_view

type ExportFormat = Literal["csv", "json"]

_SCORES = ("persona_fit", "multi_school_reach", "engagement_depth", "total_score")
_METADATA = ("run_id", "phrase", "data_source", "generated_at", "analysis_quality")
_CSV_FIELDS = (
    *_METADATA,
    "link_id",
    "commenter_id",
    "post_id",
    "rank",
    *_SCORES,
    "name",
    "commenter_name",
    "profile_url",
    "headline",
    "role",
    "org",
    "organization",
    "location",
    "persona",
    "persona_label",
    "school_ecosystem_signals",
    "multi_school_level",
    "all_post_urls",
    "explanation",
    "weak_identity",
    "needs_review",
    "analysis_status",
    "is_test_record",
    "post_url",
    "post_author",
    "post_date",
    "post_snippet",
    "phrase_match",
    "comments_retrieved",
    "comment_count_reported",
    "expected_comment_count",
    "comment_excerpt",
    "commented_at",
)


class ExportError(RuntimeError):
    """Payload-free explanation of why a snapshot cannot be exported."""


class RunNotFound(ExportError):
    pass


def csv_cell(value: object) -> object:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@dataclass(frozen=True, slots=True)
class ExportSnapshot:
    run: dict[str, object]
    posts: dict[str, dict[str, object]]
    people: dict[str, dict[str, object]]
    links: list[dict[str, object]]

    def filename(self, format_: ExportFormat) -> str:
        return f"run-{self.run['run_id']}.{format_}"

    def render(self, format_: ExportFormat) -> str:
        return self._csv() if format_ == "csv" else self._json()

    def encode(self, format_: ExportFormat, *, csv_bom: bool = False) -> bytes:
        return self.render(format_).encode("utf-8-sig" if csv_bom and format_ == "csv" else "utf-8")

    def _csv(self) -> str:
        stream = StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=_CSV_FIELDS)
        writer.writeheader()
        meta = {key: self.run[key] for key in _METADATA}
        urls: dict[str, dict[object, None]] = defaultdict(dict)
        for link in self.links:
            urls[str(link["commenter_id"])][self.posts[str(link["post_id"])]["url"]] = None
        for link in self.links:
            person = self.people[str(link["commenter_id"])]
            post = self.posts[str(link["post_id"])]
            values = {
                **meta,
                **link,
                **{key: person[key] for key in _SCORES},
                "rank": person["rank"],
                "name": person["display_name"],
                "commenter_name": person["display_name"],
                "profile_url": person["profile_url"],
                "headline": person["headline"],
                "role": person["role"],
                "org": person["organization"],
                "organization": person["organization"],
                "location": person["location"],
                "persona": person["persona_label"],
                "persona_label": person["persona_label"],
                "school_ecosystem_signals": json.dumps(
                    person["school_ecosystem_signals"], ensure_ascii=False
                ),
                "multi_school_level": person["multi_school_level"],
                "all_post_urls": json.dumps(
                    list(urls[str(link["commenter_id"])]), ensure_ascii=False
                ),
                "explanation": person["explanation"],
                "weak_identity": person["weak_identity"],
                "needs_review": person["needs_review"],
                "analysis_status": person["analysis_status"],
                "is_test_record": person["is_test_record"],
                "post_url": post["url"],
                "post_author": post["author_name"],
                "post_date": post["posted_at"],
                "post_snippet": post["snippet"],
                "phrase_match": post["phrase_match"],
                "comments_retrieved": post["comments_retrieved"],
                "comment_count_reported": post["comment_count_reported"],
                "expected_comment_count": post["expected_comment_count"],
            }
            writer.writerow({key: csv_cell(value) for key, value in values.items()})
        return stream.getvalue()

    def _json(self) -> str:
        pairs: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
        for link in self.links:
            pairs[str(link["commenter_id"]), str(link["post_id"])].append(link)
        by_person: dict[str, list[dict[str, object]]] = defaultdict(list)
        by_post: dict[str, list[dict[str, object]]] = defaultdict(list)
        for (person_id, post_id), comments in pairs.items():
            person, post = self.people[person_id], self.posts[post_id]
            by_post[post_id].append(
                {
                    "id": person_id,
                    "display_name": person["display_name"],
                    "rank": person["rank"],
                    "profile_url": person["profile_url"],
                    "comments": comments,
                }
            )
            by_person[person_id].append(
                {
                    **post,
                    "comment_excerpt": comments[0]["comment_excerpt"],
                    "comments": comments,
                }
            )
        scores = {key: {k: person[k] for k in _SCORES} for key, person in self.people.items()}
        payload = {
            "run": self.run,
            "posts": [{**value, "commenters": by_post[key]} for key, value in self.posts.items()],
            "commenters": [
                {
                    **value,
                    "scores": scores[key],
                    "score_breakdown": scores[key],
                    "posts": by_person[key],
                }
                for key, value in self.people.items()
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def load_snapshot(session: Session, run_id: str) -> ExportSnapshot:
    run = session.get(Run, run_id)
    if run is None:
        raise RunNotFound("Run not found.")
    if run.status != "completed" or run.stage < 5:
        raise ExportError("Run must finish ranking before export.")
    if not re.fullmatch(r"[A-Za-z\d_-]+", run.id, flags=re.ASCII):
        raise ExportError("Run has an invalid export ID.")
    if database_has_contacts(session, run_id):
        raise ExportError("Export blocked: stored contact details detected.")
    posts = {
        p.id: post_view(p)
        for p in session.scalars(
            select(Post).where(Post.run_id == run_id).order_by(Post.posted_at.desc(), Post.url)
        )
    }
    people = {
        p.id: {
            **commenter_view(p),
            "profile_url": p.profile_url or "not available",
            "location": p.location or "not available",
            "role": p.role or "Unknown",
            "organization": p.organization or "Unknown",
            "school_ecosystem_signals": p.signals_json.get("school_ecosystem_signals", []),
            "multi_school_level": p.multi_school_level or 0,
        }
        for p in session.scalars(
            select(Commenter)
            .where(Commenter.run_id == run_id)
            .order_by(Commenter.rank, Commenter.id)
        )
    }
    post_order = {key: idx for idx, key in enumerate(posts)}
    links = list(
        session.scalars(
            select(PostCommentLink)
            .where(PostCommentLink.run_id == run_id)
            .order_by(
                PostCommentLink.commented_at, PostCommentLink.comment_hash, PostCommentLink.id
            )
        )
    )
    if {link.commenter_id for link in links} != people.keys() or any(
        link.post_id not in posts for link in links
    ):
        raise ExportError("Export blocked: incomplete post-to-commenter links.")
    if [p["rank"] for p in people.values()] != list(range(1, len(people) + 1)):
        raise ExportError("Export blocked: ranks are not contiguous.")
    links.sort(key=lambda link: (int(people[link.commenter_id]["rank"]), post_order[link.post_id]))
    return ExportSnapshot(
        {**run_view(run), "generated_at": iso_utc(run.finished_at or run.created_at)},
        posts,
        people,
        [
            {
                "link_id": link.id,
                "post_id": link.post_id,
                "commenter_id": link.commenter_id,
                "comment_excerpt": link.comment_excerpt,
                "commented_at": iso_utc(link.commented_at),
            }
            for link in links
        ],
    )

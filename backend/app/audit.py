import ast
import json
import re
import subprocess
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from sqlalchemy import exists, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, get_settings
from app.db.models import LABELED_TEST_DATASET, Commenter, LlmCacheEntry, Post, PostCommentLink, Run
from app.providers.base import contains_contacts

_BLOCKED = {"playwright", "selenium", "puppeteer", "scrapy", "linkedin_api", "pyppeteer"}
_DIRECT_URL = re.compile(r"https?://(?:[\w-]+\.)*(?:linkedin\.com|licdn\.com)\.?(?![\w.-])", re.I)


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    passed: bool


def source_is_compliant(root: Path) -> bool:
    try:
        backend = root / "backend"
        manifest = tomllib.loads((backend / "pyproject.toml").read_text(encoding="utf-8"))
        project = manifest["project"]
        deps = [
            *project["dependencies"],
            *(d for g in project.get("optional-dependencies", {}).values() for d in g),
        ]
        if any(
            re.split(r"[^\w-]", dep.lower(), maxsplit=1)[0].replace("-", "_") in _BLOCKED
            for dep in deps
        ):
            return False
        for folder in ("app", "cli"):
            for file in (backend / folder).rglob("*.py"):
                tree = ast.parse(file.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    match node:
                        case ast.Import(names=names):
                            if any(alias.name.split(".")[0] in _BLOCKED for alias in names):
                                return False
                        case ast.ImportFrom(module=module) if module:
                            if module.split(".")[0] in _BLOCKED:
                                return False
                        case ast.Constant(value=str() as value):
                            if _DIRECT_URL.search(value):
                                return False
        for base in (
            get_settings().data_provider_base_url,
            get_settings().llm_base_url,
            get_settings().embedding_base_url,
        ):
            host = (urlsplit(base).hostname or "").lower().rstrip(".")
            if any(
                host == domain or host.endswith("." + domain)
                for domain in ("linkedin.com", "licdn.com")
            ):
                return False
    except (OSError, ValueError, SyntaxError, KeyError):
        return False
    return True


def dataset_is_labeled(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["data_source"] != LABELED_TEST_DATASET or not data["posts"] or not data["comments"]:
            return False
        for rows, required in ((data["posts"], "url"), (data["comments"], "post_url")):
            for row in rows:
                if not row[required]:
                    return False
                for field in ("url", "post_url", "commenter_profile_url"):
                    if row.get(field) and urlsplit(row[field]).hostname != "example.invalid":
                        return False
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return True


def env_is_untracked(root: Path) -> bool:
    try:
        result = subprocess.run(
            ["git", "ls-files", "--cached", "-z"],
            cwd=root,
            capture_output=True,
            check=True,
            timeout=5,
        )
        names = [p.rsplit(b"/", 1)[-1].lower() for p in result.stdout.split(b"\0")]
        return not any(
            n == b".env" or (n.startswith(b".env.") and n != b".env.example") for n in names
        )
    except (OSError, subprocess.SubprocessError):
        return False


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def database_has_contacts(session: Session, run_id: str | None = None) -> bool:
    fields = {
        Run: (Run.phrase, Run.warnings_json),
        Post: (Post.author_name, Post.snippet),
        Commenter: (
            Commenter.display_name,
            Commenter.headline,
            Commenter.role,
            Commenter.organization,
            Commenter.location,
            Commenter.explanation,
            Commenter.evidence_json,
            Commenter.signals_json,
            Commenter.uncertainty_notes,
        ),
        PostCommentLink: (PostCommentLink.comment_excerpt,),
        LlmCacheEntry: (LlmCacheEntry.payload,),
    }
    for model, columns in fields.items():
        stmt = select(*columns)
        if run_id is not None:
            stmt = stmt.where((Run.id if model is Run else model.run_id) == run_id)
        if any(
            contains_contacts(s) for row in session.execute(stmt) for v in row for s in _strings(v)
        ):
            return True
    for columns in (
        (Post.url, Post.provider_ref),
        (Commenter.profile_url, Commenter.provider_profile_id),
    ):
        stmt = select(*columns)
        if run_id is not None:
            stmt = stmt.where(columns[0].class_.run_id == run_id)
        if any(
            contains_contacts(unquote(s), identifier=True)
            for row in session.execute(stmt)
            for s in row
            if s
        ):
            return True
    return False


def _contiguous(session: Session) -> bool:
    # Stage 3/4 snapshots are intentionally unranked; check any ranked run or Stage 5 result.
    current, expected = None, 1
    ranked = Commenter.__table__.alias("ranked")
    rows = session.execute(
        select(Commenter.run_id, Commenter.rank)
        .join(Run, Run.id == Commenter.run_id)
        .where(
            (Run.stage >= 5)
            | exists().where(
                ranked.c.run_id == Run.id,
                ranked.c.rank.is_not(None),
            )
        )
        .order_by(Commenter.run_id, Commenter.rank)
    )
    for run_id, rank in rows:
        if run_id != current:
            current, expected = run_id, 1
        if rank != expected:
            return False
        expected += 1
    return True


def audit_checks(session: Session, root: Path = PROJECT_ROOT) -> list[Check]:
    checks = [
        Check("No scraping libraries or direct LinkedIn endpoints", source_is_compliant(root)),
        Check(
            "Synthetic dataset uses example.invalid and is labeled",
            dataset_is_labeled(get_settings().test_dataset_path),
        ),
        Check(".env not tracked", env_is_untracked(root)),
    ]
    try:
        orphan = session.scalar(
            select(Commenter.id)
            .where(
                ~exists().where(
                    PostCommentLink.run_id == Commenter.run_id,
                    PostCommentLink.commenter_id == Commenter.id,
                )
            )
            .limit(1)
        )
        checks.extend(
            [
                Check(
                    "No orphan commenters or links",
                    orphan is None
                    and session.execute(text("PRAGMA foreign_key_check")).first() is None,
                ),
                Check("Ranks contiguous", _contiguous(session)),
                Check("No emails or phones in stored text", not database_has_contacts(session)),
                Check(
                    "Every run has the correct data source",
                    not any(
                        source
                        != {"test": LABELED_TEST_DATASET, "supplied": "SUPPLIED", "api": "API"}.get(
                            mode
                        )
                        for mode, source in session.execute(select(Run.mode, Run.data_source))
                    ),
                ),
            ]
        )
    except SQLAlchemyError:
        checks.append(Check("Database accessible and migrated", False))
    return checks

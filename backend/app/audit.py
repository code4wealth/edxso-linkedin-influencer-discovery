import ast
import json
import re
import subprocess
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from sqlalchemy import exists, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, get_settings
from app.db.models import (
    LABELED_TEST_DATASET,
    Commenter,
    LlmCacheEntry,
    Post,
    PostCommentLink,
    Run,
    utc_now,
)
from app.providers.base import contains_contacts

_BLOCKED = {
    "playwright",
    "selenium",
    "puppeteer",
    "scrapy",
    "linkedin_api",
    "pyppeteer",
    "bs4",
    "beautifulsoup",
    "beautifulsoup4",
    "mechanize",
    "undetected",
    "undetected_chromedriver",
}
_DIRECT_URL = re.compile(r"https?://(?:[\w-]+\.)*(?:linkedin\.com|licdn\.com)\.?(?![\w.-])", re.I)
_EVASION = re.compile(
    r"\b(?:captcha|proxy[ _-]+rotation|user[ _-]+agent[ _-]+spoof\w*|"
    r"evasion[ _-]+(?:sleep|jitter))\b",
    re.I,
)
_COOKIE = {"cookie", "cookies", "set-cookie", "cookiejar", "li_at", "jsessionid"}
_HTTP = {"httpx", "requests", "urllib.request", "urllib3", "aiohttp", "http.client", "socket"}
_KEY_PATTERN = re.compile(r"\b(?:gsk_\w{40,}|AIza[\w-]{35}|sk-[\w-]{28,}|gh[pousr]_\w{30,})\b")
_LOG_METHODS = {"debug", "info", "warning", "error", "critical", "exception", "log"}
_LOG_PAYLOADS = {"api_key", "key", "response", "request", "prompt", "payload", "content", "text"}
_APPROVED = {
    "backend/app/providers/api_provider.py",
    "backend/app/llm/client.py",
    "backend/app/http_policy.py",
}


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    passed: bool
    location: str = "backend/app/audit.py:1"
    warning: bool = False


def _logs_payload(node: ast.Call) -> bool:
    name = node.func
    if not isinstance(name, ast.Attribute) or not isinstance(name.value, ast.Name):
        return False
    if name.attr not in _LOG_METHODS or name.value.id not in {"log", "_log", "logger", "logging"}:
        return False
    if name.attr == "exception" or any(
        arg.arg == "exc_info" and not (isinstance(arg.value, ast.Constant) and not arg.value.value)
        for arg in node.keywords
    ):
        return True
    for arg in node.args:
        values = (
            [v.value for v in arg.values if isinstance(v, ast.FormattedValue)]
            if isinstance(arg, ast.JoinedStr)
            else [arg]
        )
        for value in values:
            if isinstance(value, ast.Name) and value.id in _LOG_PAYLOADS:
                return True
            if isinstance(value, ast.Attribute) and value.attr in {"text", "content", "headers"}:
                return True
    return False


def source_findings(root: Path) -> list[Check]:
    findings: list[Check] = []
    try:
        backend = root / "backend"
        manifest_text = (backend / "pyproject.toml").read_text(encoding="utf-8")
        manifest = tomllib.loads(manifest_text)
        project = manifest["project"]
        deps = [
            *project["dependencies"],
            *(d for g in project.get("optional-dependencies", {}).values() for d in g),
        ]
        for dep in deps:
            if re.split(r"[^\w-]", dep.lower(), maxsplit=1)[0].replace("-", "_") in _BLOCKED:
                line = next(
                    (i for i, text in enumerate(manifest_text.splitlines(), 1) if dep in text), 1
                )
                findings.append(
                    Check("Prohibited scraping dependency", False, f"backend/pyproject.toml:{line}")
                )
        for folder in ("app", "cli"):
            for file in (backend / folder).rglob("*.py"):
                relative = file.relative_to(root).as_posix()
                tree = ast.parse(file.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    line = getattr(node, "lineno", 1)
                    loc = f"{relative}:{line}"
                    modules = []
                    match node:
                        case ast.Import(names=names):
                            modules = [alias.name for alias in names]
                        case ast.ImportFrom(module=module, names=names) if module:
                            modules = [module, *(f"{module}.{alias.name}" for alias in names)]
                        case ast.Constant(value=str() as value):
                            if _KEY_PATTERN.search(value):
                                findings.append(
                                    Check("Possible hardcoded API credential", False, loc)
                                )
                            if _DIRECT_URL.search(value):
                                findings.append(
                                    Check("Direct LinkedIn/CDN URL in runtime code", False, loc)
                                )
                            if relative != "backend/app/audit.py" and (
                                value.casefold() in _COOKIE or _EVASION.search(value)
                            ):
                                findings.append(
                                    Check(
                                        "Cookie/evasion indicator; inspect runtime use",
                                        True,
                                        loc,
                                        warning=True,
                                    )
                                )
                        case ast.Attribute(attr=attr) | ast.keyword(arg=attr) if (
                            attr and attr.casefold() in _COOKIE
                        ):
                            findings.append(Check("Cookie handling in runtime code", False, loc))
                        case ast.Call() if _logs_payload(node):
                            findings.append(Check("Possible secret or payload logging", False, loc))
                        case ast.Dict(keys=keys) if any(
                            isinstance(key, ast.Constant)
                            and isinstance(key.value, str)
                            and key.value.casefold() in _COOKIE
                            for key in keys
                        ):
                            findings.append(Check("Cookie handling in runtime code", False, loc))
                    if any(module.split(".")[0] in _BLOCKED for module in modules):
                        findings.append(Check("Prohibited scraping import", False, loc))
                    if relative not in _APPROVED and any(
                        module in _HTTP or any(module.startswith(lib + ".") for lib in _HTTP)
                        for module in modules
                    ):
                        findings.append(
                            Check("Network client outside approved adapters", False, loc)
                        )
        for file in (root / "frontend" / "app").rglob("*"):
            if file.suffix not in {".js", ".jsx", ".ts", ".tsx"}:
                continue
            for line, value in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
                loc = f"{file.relative_to(root).as_posix()}:{line}"
                if _DIRECT_URL.search(value) and re.search(
                    r"\b(?:fetch|axios|XMLHttpRequest)\b", value
                ):
                    findings.append(Check("Direct LinkedIn/CDN network call", False, loc))
                if _EVASION.search(value) or re.search(
                    r"\b(?:li_at|JSESSIONID|document\.cookie)\b", value, re.I
                ):
                    findings.append(
                        Check(
                            "Cookie/evasion indicator; inspect runtime use", True, loc, warning=True
                        )
                    )
        for base in (
            get_settings().data_provider_base_url,
            get_settings().llm_base_url,
            get_settings().llm_fallback_base_url,
            get_settings().embedding_base_url,
        ):
            host = (urlsplit(base).hostname or "").lower().rstrip(".")
            if any(
                host == domain or host.endswith("." + domain)
                for domain in ("linkedin.com", "licdn.com")
            ):
                findings.append(
                    Check("Prohibited configured service host", False, "backend/app/config.py:29")
                )
    except (OSError, ValueError, SyntaxError, KeyError):
        findings.append(Check("Cannot inspect runtime sources", False, "backend/pyproject.toml:1"))
    return sorted(set(findings), key=lambda item: (item.location, item.name))


def source_is_compliant(root: Path) -> bool:
    return all(item.passed for item in source_findings(root))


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


def env_findings(root: Path) -> list[Check]:
    try:
        ignored = (
            subprocess.run(
                ["git", "check-ignore", "-q", "--", ".env"],
                cwd=root,
                capture_output=True,
                timeout=5,
            ).returncode
            == 0
        )
        path = root / ".env.example"
        findings = [Check("Runtime .env ignored", ignored, ".gitignore:1")]
        for line, source in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            name, _, value = source.partition("=")
            if name.strip() not in {
                "DATA_PROVIDER_API_KEY",
                "EMBEDDING_API_KEY",
                "LLM_API_KEY",
                "LLM_FALLBACK_API_KEY",
            }:
                continue
            placeholder = value.strip().strip("\"'").casefold()
            if placeholder and not re.fullmatch(
                r"(?:your_[a-z0-9_]+|placeholder|changeme)", placeholder
            ):
                findings.append(
                    Check(
                        "Non-placeholder API credential in example", False, f".env.example:{line}"
                    )
                )
        return findings
    except (OSError, subprocess.SubprocessError):
        return [Check("Unable to inspect environment template", False, ".env.example:1")]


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
        Post: (Post.author_name, Post.author_headline, Post.snippet),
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
    findings = source_findings(root)
    checks = [
        Check(
            "No scraping libraries, LinkedIn endpoints or adapter bypass",
            all(f.passed for f in findings),
            "backend/app/http_policy.py:4",
        ),
        Check(
            "Synthetic dataset uses example.invalid and is labeled",
            dataset_is_labeled(get_settings().test_dataset_path),
            "backend/app/providers/test_provider.py:25",
        ),
        Check(".env not tracked", env_is_untracked(root), ".gitignore:1"),
        *findings,
        *env_findings(root),
    ]
    if not any(f.name == "Possible secret or payload logging" for f in findings):
        checks.append(Check("No payload logging indicators", True, "backend/app/llm/client.py:225"))
    try:
        cutoff = utc_now() - timedelta(days=min(get_settings().retention_days, 365000))
        expired = session.scalar(
            select(Run.id)
            .where(Run.created_at < cutoff, Run.status.not_in(("queued", "running")))
            .limit(1)
        )
        checks.append(
            Check(
                "Runs past retention: invoke CLI purge"
                if expired
                else "No purge-eligible expired runs",
                True,
                "backend/app/db/runs.py:24",
                warning=expired is not None,
            )
        )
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
                    "backend/app/db/models.py:126",
                ),
                Check(
                    "Ranks contiguous", _contiguous(session), "backend/app/pipeline/ranking.py:201"
                ),
                Check(
                    "No emails or phones in stored text",
                    not database_has_contacts(session),
                    "backend/app/providers/base.py:24",
                ),
                Check(
                    "Every run has the correct data source",
                    not any(
                        source
                        != {"test": LABELED_TEST_DATASET, "supplied": "SUPPLIED", "api": "API"}.get(
                            mode
                        )
                        for mode, source in session.execute(select(Run.mode, Run.data_source))
                    ),
                    "backend/app/db/models.py:31",
                ),
            ]
        )
    except SQLAlchemyError:
        checks.append(Check("Database accessible and migrated", False))
    return checks

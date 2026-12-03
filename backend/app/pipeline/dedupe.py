import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from hashlib import sha1
from urllib.parse import urlsplit, urlunsplit

from app.schemas.provider import CommentRecord


def normalize_url(url: str) -> str:
    """Canonicalize an HTTP(S) URL for identity matching; never resolve it."""
    parts = urlsplit(url.strip())
    host = parts.hostname
    if parts.scheme not in {"http", "https"} or not host or parts.username is not None:
        raise ValueError("Expected an absolute HTTP(S) URL without credentials.")
    host = host.lower().removeprefix("www.")
    if not host or any(char.isspace() for char in host):
        raise ValueError("Expected a valid URL host.")
    netloc = f"[{host}]" if ":" in host else host
    if parts.port is not None:
        netloc += f":{parts.port}"
    return urlunsplit((parts.scheme.lower(), netloc, parts.path.lower().rstrip("/"), "", ""))


@dataclass(frozen=True, slots=True)
class Identity:
    key: str
    profile_url: str | None = None
    weak: bool = False
    legacy_key: str | None = None


def identity_for(comment: CommentRecord) -> Identity:
    if comment.commenter_profile_url:
        try:
            url = normalize_url(comment.commenter_profile_url)
        except ValueError:
            pass  # An unusable URL is not a usable identifier.
        else:
            return Identity(f"url:{url}", profile_url=url)
    if comment.commenter_provider_id:
        return Identity(f"id:{comment.commenter_provider_id}")

    name = " ".join(comment.commenter_name.casefold().split())
    headline = " ".join((comment.headline or "").casefold().split())
    material = json.dumps([name, headline], ensure_ascii=False)
    return Identity(
        f"name_headline:{sha1(material.encode(), usedforsecurity=False).hexdigest()}",
        weak=True,
        legacy_key=f"name_headline:{material}",
    )


@dataclass(slots=True)
class CommenterGroup:
    identity: Identity
    display_name: str = ""
    headline: str | None = None
    provider_id: str | None = None
    comments: list[CommentRecord] = field(default_factory=list)


def group_commenters(comments: Iterable[CommentRecord]) -> dict[str, CommenterGroup]:
    identified = [(comment, identity_for(comment)) for comment in comments]
    urls_by_id: dict[str, set[Identity]] = defaultdict(set)
    for comment, identity in identified:
        if identity.profile_url and comment.commenter_provider_id:
            urls_by_id[comment.commenter_provider_id].add(identity)

    groups: dict[str, CommenterGroup] = {}
    for comment, identity in identified:
        if identity.profile_url is None and comment.commenter_provider_id:
            aliases = urls_by_id.get(comment.commenter_provider_id, ())
            # Keep ID-only records separate when that ID points to conflicting URLs.
            if len(aliases) == 1:
                identity = next(iter(aliases))
        group = groups.get(identity.key)
        if group is None:
            group = groups[identity.key] = CommenterGroup(identity)
        group.display_name = group.display_name or comment.commenter_name.strip()
        if comment.headline and (headline := comment.headline.strip()):
            group.headline = headline
        group.provider_id = group.provider_id or comment.commenter_provider_id
        group.comments.append(comment)
    return groups

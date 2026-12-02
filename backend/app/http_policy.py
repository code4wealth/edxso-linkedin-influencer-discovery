import httpx


def service_url(value: str) -> httpx.URL:
    """Require HTTPS for remote services and reject LinkedIn and its CDN."""
    try:
        url = httpx.URL(value)
    except (httpx.InvalidURL, ValueError):
        raise ValueError("Invalid service URL.") from None
    host = url.host.lower().rstrip(".")
    if (
        url.scheme not in {"http", "https"}
        or not host
        or "%" in host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise ValueError("Expected an HTTP(S) service base URL without credentials or parameters.")
    if any(
        host == domain or host.endswith("." + domain) for domain in ("linkedin.com", "licdn.com")
    ):
        raise ValueError("LinkedIn and its CDN are prohibited service hosts.")
    if url.scheme == "http" and url.host not in {"localhost", "127.0.0.1"}:
        raise ValueError("Service URLs require HTTPS except for localhost and 127.0.0.1.")
    return url


def service_endpoint(base: httpx.URL, path: str) -> httpx.URL:
    if not path or path.startswith("//") or any(char in path for char in "\\:?#%"):
        raise ValueError("Expected a relative service endpoint path.")
    return base.copy_with(path=base.path.rstrip("/") + "/" + path.lstrip("/"))

from __future__ import annotations

import html
import ipaddress
import re
from urllib.parse import urlparse

_BLOCKED_SVG_PATTERNS = (
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"<\s*foreignObject\b", re.IGNORECASE),
    re.compile(r"\son[a-z]+\s*=", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"<\s*iframe\b", re.IGNORECASE),
    re.compile(r"<\s*object\b", re.IGNORECASE),
    re.compile(r"<\s*embed\b", re.IGNORECASE),
)


def escape_svg_text(value: str, *, limit: int = 160) -> str:
    return html.escape(value[:limit], quote=True)


def sanitize_svg(svg: str) -> str:
    if len(svg.encode("utf-8")) > 512_000:
        raise ValueError("svg_too_large")
    for pattern in _BLOCKED_SVG_PATTERNS:
        if pattern.search(svg):
            raise ValueError("svg_unsafe_content")
    return svg


def ensure_public_http_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("asset_url_invalid_scheme")
    host = parsed.hostname
    if not host:
        raise ValueError("asset_url_missing_host")
    if host in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("asset_url_private_host")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        raise ValueError("asset_url_private_host")

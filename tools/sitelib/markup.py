"""Render prose to safe HTML: escape first, then a small closed set of inline forms."""

import html
import re
from urllib.parse import unquote, urlsplit

from sitelib.problems import Problem
from sitelib.tokens import Resolver

GITHUB_HOST = "github.com"
GITHUB_PREFIX = "/trooperthorn/"
ALLOWED_HOSTS = frozenset(
    {
        "www.linkedin.com",
        "developers.home-assistant.io",
        "www.home-assistant.io",
        "nvd.nist.gov",
        "cwe.mitre.org",
        "csrc.nist.gov",
    }
)

# Matched against already-escaped text, leftmost first: code, token, link, emphasis.
_INLINE_RE = re.compile(
    r"`(?P<code>[^`]+)`"
    r"|\{n:(?P<token>[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)\}"
    r"|\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)"
    r"|\*(?P<em>[^*]+)\*"
)


def _github_path_ok(path: str) -> bool:
    decoded = unquote(path)
    if not path.startswith(GITHUB_PREFIX) or "\\" in decoded:
        return False
    segments = decoded.split("/")[1:]
    return all(seg not in (".", "..") for seg in segments) and segments[0] == "trooperthorn"


def link_allowed(url: str) -> bool:
    """True when url is https on an allowlisted host (and path, for GitHub)."""
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
    except ValueError:
        return False
    if parts.scheme != "https" or not hostname or parts.netloc != hostname:
        return False
    if hostname == GITHUB_HOST:
        return _github_path_ok(parts.path)
    return hostname in ALLOWED_HOSTS


def format_number(value: int) -> str:
    return f"{value:,}"


def _inline(escaped: str, resolver: Resolver, file: str, problems: list[Problem]) -> str:
    def replace(match: re.Match[str]) -> str:
        if match.group("code") is not None:
            return f"<code>{match.group('code')}</code>"
        if match.group("token") is not None:
            value = resolver(match.group("token"))
            if value is None:
                problems.append(Problem("TOKEN", file, f"unresolved token {match.group(0)}"))
                return match.group(0)
            return f'<span class="num">{format_number(value)}</span>'
        if match.group("label") is not None:
            label = _inline(match.group("label"), resolver, file, problems)
            return _link(label, match.group("url"), file, problems)
        inner = _inline(match.group("em"), resolver, file, problems)
        return f"<em>{inner}</em>"

    return _INLINE_RE.sub(replace, escaped)


def _link(label: str, escaped_url: str, file: str, problems: list[Problem]) -> str:
    url = html.unescape(escaped_url)
    if not link_allowed(url):
        problems.append(Problem("LINK", file, f"link target not allowed: {url}"))
        return label
    return f'<a href="{html.escape(url, quote=True)}">{label}</a>'


def render_prose(text: str, resolver: Resolver, file: str = "") -> tuple[str, list[Problem]]:
    """Return (safe HTML, problems). All input is escaped before any markup is added."""
    problems: list[Problem] = []
    escaped = html.escape(text, quote=True)
    return _inline(escaped, resolver, file, problems), problems

"""Post-build text rules: EMDASH, ATTRIBUTION, PRIVATE-ADDR, SENTINEL, SITEMAP, SECURITY-TXT.

They scan text files under dist/ (and content/ for the address and sentinel rules) and
return Problem records. Binary files, which do not decode as UTF-8, are skipped. Every
pattern is built from escapes or parts so this source never trips the rules it enforces.
"""

import ipaddress
import json
import posixpath
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from sitelib.problems import Problem

EMDASH = "EMDASH"
ATTRIBUTION = "ATTRIBUTION"
PRIVATE_ADDR = "PRIVATE-ADDR"
SENTINEL = "SENTINEL"
SITEMAP = "SITEMAP"
ENCODING = "ENCODING"
SECURITY_TXT = "SECURITY-TXT"
_EXEMPT_TEXT = "static/fonts/OFL.txt"
_TEXT_SUFFIXES = (".html", ".htm", ".css", ".svg", ".txt", ".xml")

SENTINEL_VALUE = "__SET_ME" + "__"

_EM_DASH_FORMS = re.compile("\u2014|&md" + "ash;|&#0*8212;|&#x0*2014;", re.IGNORECASE)

_NAMES = (
    "clau" + "de",
    "anthro" + "pic",
    "open" + "ai",
    "chat" + "gpt",
    "gp" + r"t-?\d",
    "copi" + "lot",
    "gemi" + "ni",
    "code" + "x",
)
_ATTRIBUTION_PATTERNS = (
    ("model or vendor name", re.compile(r"\b(?:" + "|".join(_NAMES) + r")\b", re.IGNORECASE)),
    ("generator meta tag", re.compile(r"""name\s*=\s*["']?generator\b""", re.IGNORECASE)),
    ("attribution trailer", re.compile(r"co-authored" + r"-by\s*:", re.IGNORECASE)),
)

_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")
_PRIVATE_V4 = tuple(
    ipaddress.ip_network(n)
    for n in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "169.254.0.0/16",
        "127.0.0.0/8",
    )
)
_PRIVATE_V6 = tuple(ipaddress.ip_network(n) for n in ("fc00::/7", "fe80::/10", "::1/128"))
_INTERNAL_SUFFIXES = (
    "lan", "local", "internal", "home", "corp", "intranet", "localdomain", "home.arpa",
)  # fmt: skip
_INTERNAL_HOST = re.compile(
    r"(?<![\w-])(?:[\w-]+\.)*[\w-]+\.(?:"
    + "|".join(re.escape(s) for s in _INTERNAL_SUFFIXES)
    + r")(?![\w-])(?!\.\w)",
    re.IGNORECASE,
)
_LOCALHOST = re.compile(r"(?<![\w.-])localhost(?![\w-])", re.IGNORECASE)


def read_text(path: Path) -> str | None:
    """Return the file as text, or None when it is unreadable or not UTF-8 text."""
    try:
        data = path.read_bytes()
        return None if b"\x00" in data else data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _is_exempt(base: Path, path: Path) -> bool:
    """True for exactly static/fonts/OFL.txt relative to the scanned folder."""
    return path.relative_to(base).as_posix() == _EXEMPT_TEXT


def text_files(root: Path, folder: str) -> Iterator[tuple[str, str]]:
    """Yield (path relative to root, text) for every text file under root/folder, sorted."""
    base = root / folder
    if not base.is_dir():
        return
    for path in sorted(p for p in base.rglob("*") if p.is_file() and not _is_exempt(base, p)):
        text = read_text(path)
        if text is not None:
            yield path.relative_to(root).as_posix(), text


def unreadable_text(root: Path, folder: str) -> list[Problem]:
    """Report web text files that cannot be read as UTF-8, so no rule skips them silently."""
    base = root / folder
    if not base.is_dir():
        return []
    return [
        Problem(ENCODING, path.relative_to(root).as_posix(), "file is not readable UTF-8 text")
        for path in sorted(p for p in base.rglob("*") if p.is_file() and not _is_exempt(base, p))
        if path.suffix.lower() in _TEXT_SUFFIXES and read_text(path) is None
    ]


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def check_emdash(files: list[tuple[str, str]]) -> list[Problem]:
    problems = []
    for name, text in files:
        for match in _EM_DASH_FORMS.finditer(text):
            problems.append(Problem(EMDASH, name, f"line {_line_of(text, match.start())}: em dash"))
    return problems


def check_attribution(files: list[tuple[str, str]]) -> list[Problem]:
    problems = []
    for name, text in files:
        for label, pattern in _ATTRIBUTION_PATTERNS:
            for match in pattern.finditer(text):
                line = _line_of(text, match.start())
                problems.append(Problem(ATTRIBUTION, name, f"line {line}: {label}"))
    return problems


def _is_private_v4(raw: str) -> bool:
    try:
        addr = ipaddress.IPv4Address(raw)
    except ipaddress.AddressValueError:
        return False
    return any(addr in net for net in _PRIVATE_V4)


def _is_private_v6(raw: str) -> bool:
    try:
        addr = ipaddress.IPv6Address(raw)
    except ipaddress.AddressValueError:
        return False
    return any(addr in net for net in _PRIVATE_V6)


def _address_hits(text: str) -> list[tuple[int, str]]:
    hits = [(m.start(), m.group(0)) for m in _IPV4.finditer(text) if _is_private_v4(m.group(0))]
    hits += [(m.start(), m.group(0)) for m in _IPV6.finditer(text) if _is_private_v6(m.group(0))]
    hits += [(m.start(), m.group(0)) for m in _INTERNAL_HOST.finditer(text)]
    hits += [(m.start(), m.group(0)) for m in _LOCALHOST.finditer(text)]
    return sorted(hits)


def check_private_addr(files: list[tuple[str, str]]) -> list[Problem]:
    problems = []
    for name, text in files:
        for offset, found in _address_hits(text):
            line = _line_of(text, offset)
            message = f"line {line}: private address or internal host ({len(found)} chars)"
            problems.append(Problem(PRIVATE_ADDR, name, message))
    return problems


def check_sentinel(files: list[tuple[str, str]]) -> list[Problem]:
    problems = []
    for name, text in files:
        start = text.find(SENTINEL_VALUE)
        while start != -1:
            message = f"line {_line_of(text, start)}: placeholder {SENTINEL_VALUE} is still set"
            problems.append(Problem(SENTINEL, name, message))
            start = text.find(SENTINEL_VALUE, start + 1)
    return problems


_NOT_LISTED = "404.html"
_SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_ROBOTS_SITEMAP = re.compile(r"^Sitemap:[ ]*\S*/sitemap\.xml[ ]*$", re.MULTILINE)


def page_url_path(rel: str) -> str:
    """Map a dist HTML path to its URL path: index.html is '/', X/index.html is '/X/'."""
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def check_sitemap(root: Path, dist: str) -> list[Problem]:
    """Every dist .html but 404.html is one <loc>, and robots.txt names the sitemap."""
    base = root / dist
    robots = read_text(base / "robots.txt")
    if robots is None:
        problems = [Problem(SITEMAP, f"{dist}/robots.txt", "file is missing")]
    elif not _ROBOTS_SITEMAP.search(robots):
        problems = [Problem(SITEMAP, f"{dist}/robots.txt", "no Sitemap line naming sitemap.xml")]
    else:
        problems = []
    name = f"{dist}/sitemap.xml"
    text = read_text(base / "sitemap.xml")
    if text is None:
        return problems + [Problem(SITEMAP, name, "file is missing")]
    try:
        tree = ET.fromstring(text)  # noqa: S314 - our own build output
    except ET.ParseError as exc:
        return problems + [Problem(SITEMAP, name, f"cannot parse XML: {exc}")]
    locs = [(el.text or "").strip() for el in tree.iter(f"{_SITEMAP_NS}loc")]
    paths = [urlsplit(loc).path for loc in locs]
    for path in sorted({p for p in paths if paths.count(p) > 1}):
        problems.append(Problem(SITEMAP, name, f"{path} is listed more than once"))
    listed = set(paths)
    pages = sorted(
        p.relative_to(base).as_posix()
        for p in base.rglob("*.html")
        if p.relative_to(base).as_posix() != _NOT_LISTED
    )
    wanted = {page_url_path(rel) for rel in pages}
    for path in sorted(wanted - listed):
        problems.append(Problem(SITEMAP, name, f"{path} is not listed"))
    for path in sorted(listed - wanted):
        problems.append(Problem(SITEMAP, name, f"{path} has no page in {dist}"))
    return problems


SECURITY_TXT_FILE = ".well-known/security.txt"
SECURITY_TXT_MAX_DAYS = 365
_RFC3339 = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)")
_DISCLOSURE_ID = re.compile(r"""\bid\s*=\s*["']?disclosure["'\s>]""")


def _fields(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        name, sep, value = line.partition(":")
        if sep and not line.startswith("#"):
            found.setdefault(name.strip().lower(), []).append(value.strip())
    return found


def _rfc3339(value: str) -> datetime | None:
    if not _RFC3339.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC)


def _collected_at(base: Path) -> datetime | None:
    try:
        facts = json.loads((base / "facts.json").read_text(encoding="utf-8"))
        stamp = facts["collected_at"]
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _sitemap_origin(base: Path) -> str | None:
    text = read_text(base / "sitemap.xml")
    if text is None:
        return None
    try:
        tree = ET.fromstring(text)  # noqa: S314 - our own build output
    except ET.ParseError:
        return None
    for el in tree.iter(f"{_SITEMAP_NS}loc"):
        parts = urlsplit((el.text or "").strip())
        return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else None
    return None


def _policy_problem(base: Path, value: str) -> str | None:
    """Why a Policy URL does not resolve to a dist file holding its fragment id, or None."""
    parts = urlsplit(value)
    path = posixpath.normpath(parts.path) if parts.path else ""
    if not path.startswith("/") or ".." in parts.path.split("/"):
        return f"Policy {value} has no usable path"
    rel = path.lstrip("/")
    if parts.path.endswith("/") or not rel:
        rel = posixpath.join(rel, "index.html")
    target = base / rel
    text = read_text(target) if target.is_file() else None
    if text is None:
        return f"Policy {value} does not resolve to a file in the build"
    if parts.fragment:
        found = re.search(
            r"""\bid\s*=\s*["']?""" + re.escape(parts.fragment) + r"""["'\s>]""", text
        )
        if not found:
            return f"Policy {value} names id {parts.fragment} that is not in {rel}"
    return None


def check_security_txt(root: Path, dist: str) -> list[Problem]:
    """security.txt is valid when present, and present when any page has id="disclosure"."""
    base = root / dist
    name = f"{dist}/{SECURITY_TXT_FILE}"
    path = base / SECURITY_TXT_FILE
    if not path.is_file():
        has_section = any(
            _DISCLOSURE_ID.search(text)
            for rel, text in text_files(root, dist)
            if rel.endswith(".html")
        )
        message = 'file is missing but a page has id="disclosure"'
        return [Problem(SECURITY_TXT, name, message)] if has_section else []
    data = path.read_bytes()
    problems = []
    if any(byte > 127 for byte in data):
        problems.append(Problem(SECURITY_TXT, name, "file is not ASCII"))
    fields = _fields(data.decode("latin-1"))
    if not any(v.startswith("https://") for v in fields.get("contact", [])):
        problems.append(Problem(SECURITY_TXT, name, "no Contact line with an https:// URL"))
    problems += _expires_problems(base, name, fields.get("expires", []))
    problems += _canonical_problems(base, name, fields.get("canonical", []))
    policies = fields.get("policy", [])
    if not policies:
        problems.append(Problem(SECURITY_TXT, name, "no Policy line"))
    for value in policies:
        reason = _policy_problem(base, value)
        if reason:
            problems.append(Problem(SECURITY_TXT, name, reason))
    return problems


def _expires_problems(base: Path, name: str, values: list[str]) -> list[Problem]:
    if len(values) != 1:
        return [Problem(SECURITY_TXT, name, f"needs exactly one Expires line, found {len(values)}")]
    expires = _rfc3339(values[0])
    if expires is None:
        return [Problem(SECURITY_TXT, name, "Expires is not an RFC 3339 timestamp")]
    collected = _collected_at(base)
    if collected is None:
        return [Problem(SECURITY_TXT, name, "facts.json collected_at is missing or unreadable")]
    if expires <= collected:
        return [Problem(SECURITY_TXT, name, "Expires is not later than collected_at")]
    if expires - collected > timedelta(days=SECURITY_TXT_MAX_DAYS):
        message = f"Expires is more than {SECURITY_TXT_MAX_DAYS} days after collected_at"
        return [Problem(SECURITY_TXT, name, message)]
    return []


def _canonical_problems(base: Path, name: str, values: list[str]) -> list[Problem]:
    origin = _sitemap_origin(base)
    if origin is None:
        return []  # the SITEMAP rule reports a missing or unusable sitemap.xml
    expected = f"{origin}/{SECURITY_TXT_FILE}"
    if not values or any(v != expected for v in values):
        return [Problem(SECURITY_TXT, name, f"Canonical must be {expected}")]
    return []

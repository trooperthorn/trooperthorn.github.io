"""Pre-build rules over static assets and collection time: FONT-HASH, OG-IMAGE, CONTRAST, FRESH."""

import hashlib
import re
import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sitelib.problems import Problem

FONT_DIR = "static/fonts"
LOCK_FILE = "LOCK"
FONT_EXEMPT = frozenset({"OFL.txt", LOCK_FILE})
STATIC_DIR = "static"
IMAGE_LOCK_FILE = "static/IMAGES.LOCK"
SHARE_IMAGE = "og-card.png"
SHARE_SIZE = (1200, 630)
MAX_IMAGE_BYTES = 5 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CSS_FILE = "static/site.css"
MAX_AGE = timedelta(days=21)
TEXT_RATIO = 4.5
GRAPHIC_RATIO = 3.0
TEXT_TOKENS = ("ink", "muted", "link")
GRAPHIC_TOKENS = ("boundary", "rule-strong")
BACKGROUND = "bg"

_LOCK_LINE = re.compile(r"^(?P<digest>[0-9a-fA-F]{64}) {2}(?P<name>\S.*)$")
_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_DARK_MEDIA = re.compile(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{")
_ROOT_BLOCK = re.compile(r":root\s*\{(?P<body>[^{}]*)\}")
_PROPERTY = re.compile(r"--(?P<name>[A-Za-z0-9_-]+)\s*:\s*(?P<value>[^;}]+)")
_HEX = re.compile(r"#(?P<digits>[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\Z")

Color = tuple[int, int, int]


def _read_lock(lock: Path) -> tuple[dict[str, str], list[str]]:
    """Return ({file name: sha256}, messages) from a lock file."""
    if not lock.is_file():
        return {}, []
    name = lock.name
    try:
        text = lock.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return {}, [f"cannot read {name}: {exc}"]
    entries: dict[str, str] = {}
    messages = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        match = _LOCK_LINE.match(line)
        if match:
            entries[match.group("name")] = match.group("digest").lower()
        else:
            messages.append(f"{name} line {number} is not 'sha256  filename'")
    return entries, messages


def check_font_hash(root: Path) -> list[Problem]:
    """Every font file is listed in LOCK with a matching hash; no fonts folder passes."""
    folder = root / FONT_DIR
    if not folder.is_dir():
        return []
    entries, messages = _read_lock(folder / LOCK_FILE)
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.name not in FONT_EXEMPT)
    for path in files:
        expected = entries.get(path.name)
        if expected is None:
            messages.append(f"{path.name} is not listed in {LOCK_FILE}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            messages.append(f"{path.name} does not match its sha256 in {LOCK_FILE}")
    messages.extend(
        f"{LOCK_FILE} lists {name} but the file is missing"
        for name in sorted(set(entries) - {p.name for p in files})
    )
    return [Problem("FONT-HASH", f"{FONT_DIR}/{LOCK_FILE}", message) for message in messages]


def png_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from a PNG's IHDR chunk, or None when data is not a PNG."""
    if len(data) < 24 or data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def check_static_image_hash(root: Path) -> list[Problem]:
    """Every PNG in static/ is pinned in static/IMAGES.LOCK and is 1200x630 and at most 5 MB.

    No PNG and no lock entry passes.
    """
    folder = root / STATIC_DIR
    entries, messages = _read_lock(root / IMAGE_LOCK_FILE)
    files = (
        sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".png")
        if folder.is_dir()
        else []
    )
    for path in files:
        data = path.read_bytes()
        expected = entries.get(path.name)
        if expected is None:
            messages.append(f"{path.name} is not listed in IMAGES.LOCK")
        elif hashlib.sha256(data).hexdigest() != expected:
            messages.append(f"{path.name} does not match its sha256 in IMAGES.LOCK")
        if len(data) > MAX_IMAGE_BYTES:
            messages.append(f"{path.name} is over {MAX_IMAGE_BYTES // (1024 * 1024)} MB")
        size = png_size(data)
        if size != SHARE_SIZE:
            found = "not a PNG" if size is None else f"{size[0]}x{size[1]}"
            wanted = f"{SHARE_SIZE[0]}x{SHARE_SIZE[1]}"
            messages.append(f"{path.name} is {found}, needs {wanted}")
    messages.extend(
        f"IMAGES.LOCK lists {name} but the file is missing"
        for name in sorted(set(entries) - {p.name for p in files})
    )
    return [Problem("OG-IMAGE", IMAGE_LOCK_FILE, message) for message in messages]


def parse_color(value: str) -> Color | None:
    """Parse '#rgb' or '#rrggbb' into an (r, g, b) tuple, or None."""
    match = _HEX.match(value.strip())
    if not match:
        return None
    digits = match.group("digits")
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def _linear(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def luminance(color: Color) -> float:
    """WCAG 2 relative luminance."""
    red, green, blue = (_linear(c) for c in color)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: Color, second: Color) -> float:
    """WCAG 2 contrast ratio, from 1 to 21."""
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _matching_brace(text: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return index
    return len(text)


def _split_dark(css: str) -> tuple[str, str | None]:
    """Return (css without the dark media block, the dark block body or None)."""
    match = _DARK_MEDIA.search(css)
    if not match:
        return css, None
    end = _matching_brace(css, match.end() - 1)
    return css[: match.start()] + css[end + 1 :], css[match.end() : end]


def _properties(css: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for block in _ROOT_BLOCK.finditer(css):
        for prop in _PROPERTY.finditer(block.group("body")):
            found[prop.group("name")] = prop.group("value").strip()
    return found


def _pairs(props: dict[str, str]) -> list[tuple[str, float]]:
    text = [*TEXT_TOKENS, *sorted(n for n in props if n.startswith("status-"))]
    return [(n, TEXT_RATIO) for n in text] + [(n, GRAPHIC_RATIO) for n in GRAPHIC_TOKENS]


def _check_theme(theme: str, props: dict[str, str]) -> list[str]:
    background = parse_color(props.get(BACKGROUND, ""))
    if background is None:
        return [f"{theme}: --{BACKGROUND} is missing or not a hex colour"]
    messages = []
    for name, minimum in _pairs(props):
        color = parse_color(props.get(name, ""))
        if color is None:
            messages.append(f"{theme}: --{name} is missing or not a hex colour")
            continue
        ratio = contrast_ratio(color, background)
        if ratio < minimum:
            found = f"{ratio:.2f}:1"
            messages.append(f"{theme}: --{name} on --{BACKGROUND} is {found}, needs {minimum}:1")
    return messages


def _check_cover(theme: str, props: dict[str, str]) -> list[str]:
    """The same pairs for the --cover-* tokens, which replace the plain names on the cover."""
    prefix = "cover-"
    cover = {n.removeprefix(prefix): v for n, v in props.items() if n.startswith(prefix)}
    return _check_theme(f"{theme} cover", cover) if cover else []


def check_contrast(root: Path) -> list[Problem]:
    """Text pairs reach 4.5:1 and graphic pairs 3:1, light and dark, on the page and the cover."""
    try:
        css = (root / CSS_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [Problem("CONTRAST", CSS_FILE, f"cannot read file: {exc}")]
    light_css, dark_css = _split_dark(_COMMENT.sub("", css))
    light = _properties(light_css)
    messages = _check_theme("light", light) + _check_cover("light", light)
    if dark_css is None:
        messages.append("dark: no @media (prefers-color-scheme: dark) block")
    else:
        dark = {**light, **_properties(dark_css)}
        messages.extend(_check_theme("dark", dark) + _check_cover("dark", dark))
    return [Problem("CONTRAST", CSS_FILE, message) for message in messages]


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def check_fresh(facts: dict[str, Any], now: datetime) -> list[Problem]:
    """collected_at is no older than 21 days. The caller runs this only with --strict."""
    collected = _parse_time(facts.get("collected_at"))
    file = "data/facts.json"
    if collected is None:
        return [Problem("FRESH", file, "collected_at is missing or not an ISO timestamp")]
    age = (now if now.tzinfo else now.replace(tzinfo=UTC)) - collected
    if age > MAX_AGE:
        return [Problem("FRESH", file, f"collected_at is {age.days} days old; run collect.py")]
    return []

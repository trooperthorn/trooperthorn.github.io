"""Post-build HTML rules: CSP, NO-SCRIPT, INTERNAL-LINK, HTML-BASICS.

Pages are parsed with html.parser, never matched with regular expressions. Functions take
the path relative to the repository root (used in reports) and the page text, except the
link rule, which also needs the dist folder to resolve targets.
"""

import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from sitelib.problems import Problem

CSP = "CSP"
NO_SCRIPT = "NO-SCRIPT"
INTERNAL_LINK = "INTERNAL-LINK"
HTML_BASICS = "HTML-BASICS"

CSP_VALUE = (
    "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "base-uri 'none'; form-action 'none'"
)
REFERRER_VALUE = "no-referrer"
_RESOURCE_RELS = {
    "stylesheet", "preload", "modulepreload", "prefetch", "icon", "shortcut",
    "apple-touch-icon", "manifest", "preconnect", "dns-prefetch",
}  # fmt: skip
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")

Attrs = dict[str, str]


class Page(HTMLParser):
    """Collects the facts the rules need from one HTML document."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_attrs: Attrs | None = None
        self.head_tags: list[tuple[str, Attrs]] = []
        self.in_head = False
        self.head_seen = False
        self.h1_count = 0
        self.title_text: str | None = None
        self.description: str | None = None
        self.elements: list[tuple[str, Attrs]] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): value or "" for name, value in attrs}
        self.elements.append((tag, values))
        if tag == "html" and self.html_attrs is None:
            self.html_attrs = values
        elif tag == "head":
            self.in_head, self.head_seen = True, True
        elif self.in_head:
            self.head_tags.append((tag, values))
        if tag == "h1":
            self.h1_count += 1
        elif tag == "title" and self.title_text is None:
            self._in_title, self.title_text = True, ""
        elif tag == "meta" and values.get("name", "").lower() == "description":
            self.description = values.get("content", "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and self.title_text is not None:
            self.title_text += data


def parse_page(text: str) -> Page:
    page = Page()
    page.feed(text)
    page.close()
    return page


def _head_problems(page: Page) -> list[str]:
    if not page.head_seen:
        return ["no <head> element"]
    first = [(tag, attrs) for tag, attrs in page.head_tags[:3]]
    first += [("", {})] * (3 - len(first))
    problems = []
    tag, attrs = first[0]
    if tag != "meta" or "charset" not in attrs:
        problems.append("first tag in <head> must be <meta charset>")
    tag, attrs = first[1]
    if tag != "meta" or attrs.get("http-equiv", "").lower() != "content-security-policy":
        problems.append("second tag in <head> must be the Content-Security-Policy meta")
    elif attrs.get("content") != CSP_VALUE:
        problems.append("Content-Security-Policy value is not the required policy")
    tag, attrs = first[2]
    if tag != "meta" or attrs.get("name", "").lower() != "referrer":
        problems.append("third tag in <head> must be the referrer meta")
    elif attrs.get("content") != REFERRER_VALUE:
        problems.append(f"referrer meta content must be {REFERRER_VALUE}")
    return problems


def check_csp(name: str, page: Page) -> list[Problem]:
    return [Problem(CSP, name, message) for message in _head_problems(page)]


def _is_cross_origin(url: str) -> bool:
    url = url.strip()
    return url.startswith("//") or bool(_SCHEME.match(url))


def _loads_resource(tag: str, attrs: Attrs) -> bool:
    if tag == "link":
        return bool(_RESOURCE_RELS & set(attrs.get("rel", "").lower().split()))
    return tag in {"image", "use", "script"}


def _element_problems(tag: str, attrs: Attrs) -> list[str]:
    problems = []
    if tag == "script":
        problems.append("<script> element")
    for attr in sorted(attrs):
        if attr == "style":
            problems.append(f"style attribute on <{tag}>")
        elif attr.startswith("on"):
            problems.append(f"{attr} attribute on <{tag}>")
    if _is_cross_origin(attrs.get("src", "")):
        problems.append(f"cross-origin src on <{tag}>: {attrs['src']}")
    if _loads_resource(tag, attrs) and _is_cross_origin(attrs.get("href", "")):
        problems.append(f"cross-origin href on <{tag}>: {attrs['href']}")
    return problems


def check_no_script(name: str, page: Page) -> list[Problem]:
    return [
        Problem(NO_SCRIPT, name, message)
        for tag, attrs in page.elements
        for message in _element_problems(tag, attrs)
    ]


def _link_urls(page: Page) -> list[str]:
    urls = []
    for tag, attrs in page.elements:
        if tag == "base":
            continue
        urls += [attrs[a] for a in ("href", "src") if attrs.get(a, "").strip()]
    return urls


def _resolve(dist: Path, page_rel: str, url: str) -> Path | None:
    """Return the dist file a link points at, or None when the link is not internal.

    A link that climbs out of dist resolves to a path that cannot exist.
    """
    url = url.strip()
    if url.startswith("#") or url.startswith("//") or _SCHEME.match(url):
        return None
    path = unquote(urlsplit(url).path)
    if not path:
        return None
    base = "" if path.startswith("/") else posixpath.dirname(page_rel)
    clean = posixpath.normpath(posixpath.join(base, path.lstrip("/")))
    if clean == ".." or clean.startswith("../"):
        return dist / "outside-dist" / "missing"
    if path.endswith("/") or clean == ".":
        clean = posixpath.join(clean, "index.html")
    parts = clean.split("/")
    if any("\\" in part or ":" in part for part in parts):
        return dist / "outside-dist" / "missing"
    return dist.joinpath(*parts)


def _exists(target: Path, dist: Path) -> bool:
    """True when the target is a file in dist, matching letter case exactly like Pages."""
    current = dist
    for part in target.relative_to(dist).parts:
        if not current.is_dir() or part not in {entry.name for entry in current.iterdir()}:
            return False
        current = current / part
    if current.is_dir():
        return _exists(current / "index.html", dist)
    return current.is_file()


def check_internal_links(name: str, page: Page, dist: Path, page_rel: str) -> list[Problem]:
    problems = []
    for url in _link_urls(page):
        target = _resolve(dist, page_rel, url)
        if target is not None and not _exists(target, dist):
            problems.append(Problem(INTERNAL_LINK, name, f"link does not resolve to a file: {url}"))
    return problems


def check_basics(name: str, page: Page) -> list[Problem]:
    messages = []
    if (page.html_attrs or {}).get("lang") != "en":
        messages.append('<html> must have lang="en"')
    if page.h1_count != 1:
        messages.append(f"expected exactly one <h1>, found {page.h1_count}")
    if not (page.title_text or "").strip():
        messages.append("missing or empty <title>")
    if not (page.description or "").strip():
        messages.append("missing or empty meta description")
    return [Problem(HTML_BASICS, name, message) for message in messages]

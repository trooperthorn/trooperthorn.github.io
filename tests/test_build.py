"""Build tests: the fixture site builds every documented file, passes the gate, and is stable."""

import contextlib
import hashlib
import html
import io
import json
import re
import shutil
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import build
import check
from sitelib import assets, content, htmlrules, icons, prerules, promote, render, render_policy

REPO = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "site_basic"
XSS = "<script>alert(1)</script>"
ESCAPED_XSS = "&lt;script&gt;alert(1)&lt;/script&gt;"
EXPECTED_FILES = {
    ".nojekyll",
    "404.html",
    "SHA256SUMS",
    "facts.json",
    "images/ha_int_demo/Screenshots/main-ui.png",
    "index.html",
    "method.html",
    "projects/demo-panel.html",
    "projects/index.html",
    "robots.txt",
    "security.html",
    "sitemap.xml",
    "static/apple-touch-icon.png",
    "static/favicon-192.png",
    "static/favicon.svg",
    "static/fonts/IBMPlexMono-Regular-Latin1.woff2",
    "static/fonts/IBMPlexSansVar-Roman-Latin1.woff2",
    "static/fonts/LOCK",
    "static/fonts/OFL.txt",
    "static/IMAGES.LOCK",
    "static/og-card.png",
    "static/print.css",
    "static/site.css",
}
NEW_PROJECT = """repo = "ha_int_new"
title = "New Panel"
kind = "integration"
origin = "original"
tier = "table"
order = 9
group = "integrations"
summary = "A newer project that is waiting for its documents."
problem = "Readers need a second example."
why = "It proves promotion works."
built = ["A thing."]
known_limits = ["Nothing is shipped yet."]

[headings]
problem = "A second example shows how promotion works"
built = "I built a small panel that waits for its documents"
claims = "Each claim names its code"
limits = "Nothing is shipped yet"
evidence = "Every count here is read from the repository"

[promote]
when_paths = ["docs/security.md", "docs/threat-model.md"]
replaces = "demo-panel"
"""


def run_build(root: Path, *flags: str) -> tuple[int, list[str]]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = build.main(["--root", str(root), *flags])
    return code, out.getvalue().splitlines()


def tree_bytes(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


class LinkCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("href", "src") and value is not None:
                self.links.append((tag, value))


class SiteCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        shutil.copytree(FIXTURE, self.root)
        shutil.copytree(REPO / "static", self.root / "static")
        shutil.copytree(REPO / "templates", self.root / "templates")
        self.dist = self.root / "dist"

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")

    def build_ok(self) -> None:
        code, lines = run_build(self.root)
        self.assertEqual((code, lines), (0, []))

    def read(self, rel: str) -> str:
        return (self.dist / rel).read_text(encoding="utf-8")

    def html_files(self) -> list[Path]:
        return sorted(self.dist.rglob("*.html"))

    def load_facts(self) -> dict:
        return json.loads((self.root / "data" / "facts.json").read_text(encoding="utf-8"))

    def save_facts(self, facts: dict) -> None:
        text = json.dumps(facts, indent=2, sort_keys=True) + "\n"
        (self.root / "data" / "facts.json").write_text(text, encoding="utf-8", newline="\n")

    def add_new_project(self, paths: dict[str, bool]) -> None:
        (self.root / "content" / "projects" / "demo-new.toml").write_text(
            NEW_PROJECT, encoding="utf-8", newline="\n"
        )
        facts = self.load_facts()
        facts["repos"]["ha_int_new"] = {"html_url": "https://github.com/trooperthorn/ha_int_new"}
        facts["repos"]["ha_int_new"]["paths"] = paths
        facts["public_repos"].append("ha_int_new")
        self.save_facts(facts)


class OutputTest(SiteCase):
    def test_every_documented_file_is_written(self):
        self.build_ok()
        found = {p.relative_to(self.dist).as_posix() for p in self.dist.rglob("*") if p.is_file()}
        self.assertEqual(found, EXPECTED_FILES)

    def test_post_check_and_pre_check_pass_on_output(self):
        self.build_ok()
        self.assertEqual(check.run_post(self.root, strict=True), [])
        self.assertEqual(check.run_pre(self.root), [])

    def test_two_builds_are_byte_identical(self):
        self.build_ok()
        self.assertEqual(run_build(self.root, "--out", "second"), (0, []))
        self.assertEqual(tree_bytes(self.dist), tree_bytes(self.root / "second"))

    def test_rebuild_over_previous_build_is_identical(self):
        self.build_ok()
        first = tree_bytes(self.dist)
        (self.dist / "stale.html").write_text("old", encoding="utf-8")
        self.build_ok()
        self.assertEqual(tree_bytes(self.dist), first)

    def test_output_has_lf_line_endings_and_no_timestamps_but_collected_at(self):
        self.build_ok()
        for path in self.dist.rglob("*"):
            if path.is_file() and path.suffix in {".html", ".css", ".svg", ".json"}:
                self.assertNotIn(b"\r", path.read_bytes(), path.name)
        self.assertIn("2026-12-06", self.read("index.html"))

    def test_crlf_static_files_are_normalized(self):
        css = self.root / "static" / "site.css"
        css.write_bytes(css.read_bytes().replace(b"\n", b"\r\n"))
        self.build_ok()
        self.assertNotIn(b"\r", (self.dist / "static" / "site.css").read_bytes())

    def test_fonts_are_copied_byte_identical_and_real_repo_assets_pass(self):
        self.build_ok()
        for name in ("IBMPlexSansVar-Roman-Latin1.woff2", "IBMPlexMono-Regular-Latin1.woff2"):
            built = (self.dist / "static" / "fonts" / name).read_bytes()
            self.assertEqual(built, (REPO / "static" / "fonts" / name).read_bytes())
        self.assertEqual(check.run_post(self.root, strict=True), [])

    def test_head_follows_the_documented_order(self):
        self.build_ok()
        page = htmlrules.parse_page(self.read("index.html"))
        keys = []
        for tag, attrs in page.head_tags:
            label = "charset" if "charset" in attrs else ""
            for name in ("http-equiv", "name", "property", "rel"):
                label = label or attrs.get(name, "")
            keys.append(f"{tag}:{label}")
        self.assertEqual(
            keys,
            [
                "meta:charset", "meta:Content-Security-Policy", "meta:referrer",
                "meta:color-scheme", "meta:viewport",
                "title:", "meta:description", "link:canonical", "meta:og:title",
                "meta:og:description", "meta:og:url", "meta:og:type", "meta:og:site_name",
                "meta:og:locale", "meta:og:image", "meta:og:image:width", "meta:og:image:height",
                "meta:og:image:alt", "meta:twitter:card", "meta:twitter:image:alt",
                "link:stylesheet", "link:stylesheet", "link:preload", "link:icon",
                "link:icon", "link:apple-touch-icon",
            ],
        )  # fmt: skip

    def set_verification(self, body: str) -> None:
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text + "\n[verification]\n" + body, encoding="utf-8", newline="\n")

    def test_google_verification_only_on_index(self):
        self.set_verification('google = "g-token_42"\n')
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            expected = "g-token_42" if rel == "index.html" else None
            self.assertEqual(self.meta(rel, "name", "google-site-verification"), expected, rel)
        self.assertIsNone(self.meta("index.html", "name", "msvalidate.01"))

    def test_bing_verification_only_on_index(self):
        self.set_verification('bing = "B1NG-token_42"\n')
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            expected = "B1NG-token_42" if rel == "index.html" else None
            self.assertEqual(self.meta(rel, "name", "msvalidate.01"), expected, rel)
        self.assertIsNone(self.meta("index.html", "name", "google-site-verification"))

    def test_no_verification_meta_when_unset(self):
        self.build_ok()
        for path in self.html_files():
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("google-site-verification", text, path.name)
            self.assertNotIn("msvalidate", text, path.name)

    def head_keys(self, rel: str) -> list[str]:
        keys = []
        for tag, attrs in self.head_of(rel):
            label = "charset" if "charset" in attrs else ""
            for name in ("http-equiv", "name", "property", "rel"):
                label = label or attrs.get(name, "")
            keys.append(f"{tag}:{label}")
        return keys

    def test_verification_meta_position_in_head(self):
        self.set_verification('google = "g42"\nbing = "b42"\n')
        self.build_ok()
        keys = self.head_keys("index.html")
        google = keys.index("meta:google-site-verification")
        self.assertEqual(keys[google - 1], "meta:twitter:image:alt")
        self.assertEqual(keys[google + 1], "meta:msvalidate.01")
        self.assertEqual(keys[google + 2], "link:stylesheet")
        self.assertLess(keys.index("meta:twitter:card"), google)

    def test_head_first_three_tags_unchanged_with_verification(self):
        self.set_verification('google = "g42"\nbing = "b42"\n')
        self.build_ok()
        self.assertEqual(
            self.head_keys("index.html")[:3],
            ["meta:charset", "meta:Content-Security-Policy", "meta:referrer"],
        )

    def meta(self, rel: str, key: str, name: str) -> str | None:
        return self.head_value(self.head_of(rel), "meta", key, name, "content")

    def test_og_image_absolute_and_from_site_url(self):
        self.edit("content/site.toml", "https://trooperthorn.github.io", "https://cards.example.test")
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            self.assertEqual(
                self.meta(rel, "property", "og:image"),
                "https://cards.example.test/static/og-card.png",
                rel,
            )

    def test_og_image_dimensions_come_from_ihdr(self):
        self.build_ok()
        header = (self.dist / "static" / "og-card.png").read_bytes()[16:24]
        width, height = (int.from_bytes(header[:4], "big"), int.from_bytes(header[4:], "big"))
        self.assertEqual(self.meta("index.html", "property", "og:image:width"), str(width))
        self.assertEqual(self.meta("index.html", "property", "og:image:height"), str(height))
        self.assertEqual((width, height), assets.SHARE_SIZE)

    def test_og_image_file_exists_in_dist(self):
        self.build_ok()
        built = (self.dist / "static" / "og-card.png").read_bytes()
        self.assertEqual(built, (REPO / "static" / "og-card.png").read_bytes())
        lock = (self.dist / "static" / "IMAGES.LOCK").read_text(encoding="utf-8")
        self.assertIn(hashlib.sha256(built).hexdigest(), lock)

    def test_twitter_card_summary_large_image_with_png(self):
        self.build_ok()
        self.assertEqual(
            self.meta("index.html", "name", "twitter:card"), "summary_large_image"
        )
        alt = self.meta("index.html", "property", "og:image:alt")
        self.assertEqual(self.meta("index.html", "name", "twitter:image:alt"), alt)

    def test_text_only_preview_without_png(self):
        (self.root / "static" / "og-card.png").unlink()
        (self.root / "static" / "IMAGES.LOCK").unlink()
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            self.assertEqual(self.meta(rel, "name", "twitter:card"), "summary", rel)
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("og:image", text, rel)
            self.assertNotIn("twitter:image", text, rel)
        self.assertFalse((self.dist / "static" / "og-card.png").exists())

    def test_share_alt_falls_back_to_name_and_role(self):
        self.build_ok()
        self.assertEqual(
            self.meta("index.html", "property", "og:image:alt"), "Pat Example, Solutions Architect"
        )

    def test_share_alt_comes_from_copy_key_and_is_escaped(self):
        self.edit("content/site.toml", "[copy]\n", '[copy]\nshare_alt = "A card & more"\n')
        self.build_ok()
        self.assertIn('content="A card &amp; more"', self.read("index.html"))

    def test_share_alt_has_no_digits(self):
        site = tomllib.loads((REPO / "content" / "site.toml").read_text(encoding="utf-8"))
        alt = site["copy"]["share_alt"]
        self.assertTrue(alt)
        self.assertFalse(re.search(r"\d", alt))
        self.assertNotIn("\u2014", alt)

    def test_icon_links_resolve_and_sizes_match_generated_width(self):
        self.build_ok()
        page = htmlrules.parse_page(self.read("index.html"))
        links = {a.get("href"): a for tag, a in page.head_tags if tag == "link"}
        png = links["/static/favicon-192.png"]
        self.assertEqual(png["type"], "image/png")
        self.assertEqual(png["sizes"], icons.FAVICON_SIZES)
        self.assertIn("apple-touch-icon", links["/static/apple-touch-icon.png"]["rel"])
        for href in links:
            if href.endswith(".png"):
                self.assertTrue((self.dist / href.lstrip("/")).is_file(), href)
        header = (self.dist / "static" / "favicon-192.png").read_bytes()[16:20]
        width = int.from_bytes(header, "big")
        self.assertEqual(png["sizes"], f"{width}x{width}")

    def test_color_scheme_meta_after_referrer(self):
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            tags = self.head_of(rel)
            names = [attrs.get("name") for tag, attrs in tags if tag == "meta"]
            self.assertEqual(names.count("color-scheme"), 1, rel)
            self.assertEqual(
                names.index("color-scheme"), names.index("referrer") + 1, rel
            )
            self.assertEqual(
                self.head_value(tags, "meta", "name", "color-scheme", "content"),
                "light dark",
                rel,
            )

    def preloads(self, rel: str) -> list[dict]:
        return [a for tag, a in self.head_of(rel) if tag == "link" and a.get("rel") == "preload"]

    def test_font_preload_is_same_origin_with_crossorigin(self):
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            found = self.preloads(rel)
            self.assertEqual(len(found), 1, rel)
            attrs = found[0]
            self.assertEqual(attrs["href"], "/static/fonts/IBMPlexSansVar-Roman-Latin1.woff2")
            self.assertEqual(attrs["as"], "font")
            self.assertEqual(attrs["type"], "font/woff2")
            self.assertIn("crossorigin", attrs)
            self.assertTrue(attrs["href"].startswith("/") and not attrs["href"].startswith("//"))

    def test_preload_points_at_a_locked_font(self):
        self.build_ok()
        href = self.preloads("index.html")[0]["href"]
        name = href.rsplit("/", 1)[1]
        self.assertTrue((self.dist / href.lstrip("/")).is_file())
        lock = (REPO / "static" / "fonts" / "LOCK").read_text(encoding="utf-8")
        self.assertIn(name, [line.split()[-1] for line in lock.splitlines() if line.strip()])

    def head_of(self, rel: str) -> list:
        return htmlrules.parse_page(self.read(rel)).head_tags

    @staticmethod
    def head_value(tags: list, tag: str, key: str, name: str, attr: str) -> str | None:
        for found, attrs in tags:
            if found == tag and attrs.get(key) == name:
                return attrs.get(attr)
        return None

    def test_canonical_matches_og_url_on_every_page_but_404(self):
        self.build_ok()
        checked = 0
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            if rel == "404.html":
                continue
            tags = self.head_of(rel)
            canonical = self.head_value(tags, "link", "rel", "canonical", "href")
            og_url = self.head_value(tags, "meta", "property", "og:url", "content")
            self.assertTrue(canonical, rel)
            self.assertEqual(canonical, og_url, rel)
            checked += 1
        self.assertGreater(checked, 3)

    def test_canonical_matches_sitemap_loc(self):
        self.build_ok()
        canonicals = []
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            if rel != "404.html":
                tags = self.head_of(rel)
                canonicals.append(self.head_value(tags, "link", "rel", "canonical", "href"))
        self.assertEqual(sorted(canonicals), sorted(self.sitemap_locs()))

    def test_og_site_name_and_locale_on_every_page(self):
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            tags = self.head_of(rel)
            site_name = self.head_value(tags, "meta", "property", "og:site_name", "content")
            locale = self.head_value(tags, "meta", "property", "og:locale", "content")
            self.assertEqual(site_name, "Pat Example", rel)
            self.assertEqual(locale, "en_US", rel)

    def test_404_is_noindex_without_canonical_or_og_url(self):
        self.build_ok()
        tags = self.head_of("404.html")
        self.assertEqual(self.head_value(tags, "meta", "name", "robots", "content"), "noindex")
        self.assertIsNone(self.head_value(tags, "link", "rel", "canonical", "href"))
        self.assertIsNone(self.head_value(tags, "meta", "property", "og:url", "content"))
        home = self.head_of("index.html")
        self.assertIsNone(self.head_value(home, "meta", "name", "robots", "content"))

    def test_404_lists_featured_projects(self):
        self.build_ok()
        collector = LinkCollector()
        collector.feed(self.read("404.html"))
        hrefs = [value for _, value in collector.links]
        self.assertIn("/projects/demo-panel.html", hrefs)

    def test_robots_txt_names_sitemap(self):
        self.build_ok()
        self.assertEqual(
            self.read("robots.txt"),
            "User-agent: *\nAllow: /\nSitemap: https://trooperthorn.github.io/sitemap.xml\n",
        )

    def sitemap_locs(self) -> list[str]:
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        tree = ET.fromstring(self.read("sitemap.xml"))  # noqa: S314 - the build's own output
        return [el.text or "" for el in tree.iter(f"{ns}loc")]

    def test_sitemap_lists_every_page_except_404(self):
        self.build_ok()
        base = "https://trooperthorn.github.io"
        expected = set()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            if rel == "404.html":
                continue
            if rel == "index.html":
                expected.add(base + "/")
            elif rel.endswith("/index.html"):
                expected.add(base + "/" + rel[: -len("index.html")])
            else:
                expected.add(base + "/" + rel)
        locs = self.sitemap_locs()
        self.assertEqual(len(locs), len(set(locs)))
        self.assertEqual(set(locs), expected)
        self.assertNotIn("404", self.read("sitemap.xml"))

    def test_projects_index_canonical_trailing_slash(self):
        self.build_ok()
        tags = self.head_of("projects/index.html")
        url = "https://trooperthorn.github.io/projects/"
        self.assertEqual(self.head_value(tags, "link", "rel", "canonical", "href"), url)
        self.assertEqual(self.head_value(tags, "meta", "property", "og:url", "content"), url)

    def test_sitemap_lists_projects_index_once(self):
        self.build_ok()
        locs = self.sitemap_locs()
        url = "https://trooperthorn.github.io/projects/"
        self.assertEqual(locs.count(url), 1)
        self.assertEqual(locs.index(url), locs.index(url.replace("projects/", "method.html")) + 1)

    def test_sitemap_has_no_lastmod(self):
        self.build_ok()
        self.assertNotIn("lastmod", self.read("sitemap.xml"))

    def test_discovery_files_are_deterministic(self):
        self.build_ok()
        self.assertEqual(run_build(self.root, "--out", "second"), (0, []))
        second = self.root / "second"
        sums = self.read("SHA256SUMS")
        for name in ("robots.txt", "sitemap.xml"):
            self.assertEqual((self.dist / name).read_bytes(), (second / name).read_bytes())
            self.assertIn(f"  {name}\n", sums)

    def test_bundled_stylesheet_passes_the_contrast_rule(self):
        self.assertEqual(assets.check_contrast(REPO), [])


class TitleTest(SiteCase):
    def title_of(self, rel: str) -> str:
        match = re.search(r"<title>(.*?)</title>", self.read(rel), re.S)
        self.assertIsNotNone(match, rel)
        return html.unescape(match.group(1))

    def meta(self, rel: str, key: str, value: str) -> str:
        match = re.search(rf'<meta {key}="{re.escape(value)}" content="([^"]*)">', self.read(rel))
        self.assertIsNotNone(match, f"{rel} {value}")
        return html.unescape(match.group(1))

    def test_home_title_and_description_come_from_copy(self):
        title, description = "Pat Example: Identity and PKI", "Identity work, stated plainly."
        self.edit(
            "content/site.toml",
            "[copy]\n",
            f'[copy]\nhome_title = "{title}"\nhome_description = "{description}"\n',
        )
        self.build_ok()
        self.assertEqual(self.title_of("index.html"), title)
        self.assertEqual(self.meta("index.html", "name", "description"), description)
        self.assertEqual(self.meta("index.html", "property", "og:description"), description)

    def test_home_title_falls_back_when_copy_key_absent(self):
        self.build_ok()
        site = self.root / "content" / "site.toml"
        self.assertNotIn("home_title", site.read_text(encoding="utf-8"))
        self.assertEqual(self.title_of("index.html"), "Pat Example, Solutions Architect")
        self.assertIn("Home Assistant", self.meta("index.html", "name", "description"))

    def test_every_non_home_title_ends_with_owner_name(self):
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            if rel != "index.html":
                self.assertTrue(self.title_of(rel).endswith(" | Pat Example"), rel)

    def test_owner_name_never_doubled_in_titles(self):
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            self.assertEqual(self.title_of(rel).count("Pat Example"), 1, rel)

    def test_home_description_at_most_160_chars(self):
        self.assertLessEqual(len(self.real_site()["copy"]["home_description"]), 160)

    def test_og_title_matches_title(self):
        self.build_ok()
        for path in self.html_files():
            rel = path.relative_to(self.dist).as_posix()
            self.assertEqual(self.meta(rel, "property", "og:title"), self.title_of(rel), rel)

    def real_site(self) -> dict:
        import tomllib

        with (REPO / "content" / "site.toml").open("rb") as handle:
            return tomllib.load(handle)

    PANEL = "projects/demo-panel.html"
    PANEL_TOML = "content/projects/demo-panel.toml"
    PANEL_SUMMARY = 'summary = "Talks to a demo alarm panel over a serial line."\n'
    PANEL_TITLE = 'page_title = "Demo Panel: alarm panel integration"\n'

    def test_project_title_uses_page_title_with_suffix(self):
        self.edit(self.PANEL_TOML, self.PANEL_SUMMARY, self.PANEL_SUMMARY + self.PANEL_TITLE)
        self.build_ok()
        self.assertEqual(
            self.title_of(self.PANEL), "Demo Panel: alarm panel integration | Pat Example"
        )

    def test_project_meta_falls_back_to_summary(self):
        self.build_ok()
        self.assertEqual(self.title_of(self.PANEL), "Demo Panel | Pat Example")
        summary = "Talks to a demo alarm panel over a serial line."
        self.assertEqual(self.meta(self.PANEL, "name", "description"), summary)
        self.assertEqual(self.meta(self.PANEL, "property", "og:description"), summary)

    def test_project_description_replaces_summary_in_meta(self):
        given = "A short <b>search</b> description."
        line = f'description = "{given}"\n'
        self.edit(self.PANEL_TOML, self.PANEL_SUMMARY, self.PANEL_SUMMARY + line)
        self.build_ok()
        self.assertEqual(self.meta(self.PANEL, "name", "description"), given)
        self.assertEqual(self.meta(self.PANEL, "property", "og:description"), given)
        self.assertNotIn("<b>search</b>", self.read(self.PANEL))

    def test_all_featured_descriptions_within_limit(self):
        import tomllib

        featured = 0
        for path in sorted((REPO / "content" / "projects").glob("*.toml")):
            project = tomllib.loads(path.read_text(encoding="utf-8"))
            if project.get("tier") != "featured":
                continue
            featured += 1
            for key in ("page_title", "description"):
                self.assertTrue(project.get(key), f"{path.name} lacks {key}")
            self.assertLessEqual(len(project["description"]), 160, path.name)
        self.assertGreater(featured, 0)

    def test_og_title_matches_title_on_project_pages(self):
        self.edit(self.PANEL_TOML, self.PANEL_SUMMARY, self.PANEL_SUMMARY + self.PANEL_TITLE)
        self.build_ok()
        pages = sorted((self.dist / "projects").glob("*.html"))
        self.assertTrue(pages)
        for path in pages:
            rel = path.relative_to(self.dist).as_posix()
            self.assertEqual(self.meta(rel, "property", "og:title"), self.title_of(rel), rel)


class ContentTest(SiteCase):
    def test_featured_projects_get_pages_and_table_projects_do_not(self):
        self.build_ok()
        self.assertTrue((self.dist / "projects" / "demo-panel.html").is_file())
        self.assertFalse((self.dist / "projects" / "demo-fork.html").exists())
        index = self.read("index.html")
        self.assertIn('href="/projects/demo-panel.html"', index)
        self.assertNotIn("demo-fork.html", index)

    def test_table_project_is_in_a_stacked_group_table_with_labels(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertNotIn("index-table", index)
        projects = self.read("projects/index.html")
        self.assertIn('<table class="stack index-table">', projects)
        self.assertIn("<caption>Forks</caption>", projects)
        self.assertIn('data-label="What it does"', projects)
        self.assertIn("Demo Fork", projects)

    def table_rows(self, text: str) -> list[str]:
        return re.findall(r'<th scope="row" data-label="Project"><a [^>]*>([^<]*)</a>', text)

    def test_projects_index_written(self):
        self.build_ok()
        self.assertTrue((self.dist / "projects" / "index.html").is_file())
        page = self.read("projects/index.html")
        self.assertIn("<title>All shown projects | Pat Example</title>", page)
        self.assertIn('<h1 id="top">All shown projects</h1>', page)
        self.assertRegex(page, r'<meta name="description" content="[^"]+">')

    def test_projects_index_lists_featured_projects_first(self):
        self.build_ok()
        page = self.read("projects/index.html")
        featured = []
        for path in sorted((self.root / "content" / "projects").glob("*.toml")):
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            if data.get("tier") == "featured":
                featured.append(f'<a href="/projects/{path.stem}.html">')
        self.assertTrue(featured)
        section = page.index('<section id="featured" aria-labelledby="featured-h">')
        self.assertLess(section, page.index('id="everything"'))
        for link in featured:
            self.assertIn(link, page[section:page.index('id="everything"')])

    def test_projects_index_lists_every_table_project(self):
        self.build_ok()
        expected = []
        for path in sorted((self.root / "content" / "projects").glob("*.toml")):
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            if data["tier"] == "table":
                expected.append(html.escape(data["title"]))
        self.assertTrue(expected)
        found = self.table_rows(self.read("projects/index.html"))
        self.assertEqual(sorted(found), sorted(expected))
        self.assertEqual(self.table_rows(self.read("index.html")), [])

    def test_projects_index_keeps_index_table_class_and_everything_id(self):
        self.build_ok()
        page = self.read("projects/index.html")
        self.assertIn('<section id="everything" aria-labelledby="everything-h" class="wide">', page)
        self.assertIn('<table class="stack index-table">', page)

    def test_work_section_links_to_projects_and_connections(self):
        self.build_ok()
        work = self.read("index.html").split('<section id="work"')[1].split("</section>")[0]
        onward = work.split('<p class="onward">')[1]
        self.assertEqual(
            re.findall(r'href="([^"]+)"', onward), ["/projects/", "/security.html#diagram"]
        )

    def test_index_has_no_everything_section(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertNotIn('id="everything"', index)
        self.assertNotIn("everything-h", index)

    def test_diagram_text_table_is_not_given_the_index_table_class(self):
        self.build_ok()
        found = 0
        for page in self.dist.rglob("*.html"):
            html = page.read_text(encoding="utf-8")
            for chunk in html.split('<details class="diagram-table">')[1:]:
                found += 1
                table = chunk.split("<table", 1)[1].split(">", 1)[0]
                self.assertNotIn("index-table", table, page.name)
        self.assertGreater(found, 0)

    def test_index_shows_numbers_from_facts_and_ranked_claim(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertIn(
            '<span class="num">1</span> of <span class="num">2</span> shown repositories pin',
            self.read("security.html"),
        )
        self.assertIn("/security.html#claim-demo-panel-ws-gating", index)
        self.assertIn("(self-reported)", index)

    def set_aggregates(self, **values) -> None:
        facts = self.load_facts()
        for key, value in values.items():
            if value is None:
                facts["aggregates"].pop(key, None)
            else:
                facts["aggregates"][key] = value
        self.save_facts(facts)

    def test_supply_chain_fact_uses_aggregates(self):
        self.set_aggregates(actions_sha_pinned=7, shown_repos=9, attestation=3)
        self.build_ok()
        page = self.read("security.html")
        self.assertIn(
            '<span class="num">7</span> of <span class="num">9</span> shown repositories pin '
            "every GitHub Action they use to a commit SHA, and "
            '<span class="num">3</span> have a workflow step',
            page,
        )

    def test_supply_chain_fact_omitted_when_aggregate_missing(self):
        for key in ("actions_sha_pinned", "attestation"):
            with self.subTest(key=key):
                self.set_aggregates(**{key: None})
                self.build_ok()
                self.assertNotIn("shown repositories pin", self.read("security.html"))
                self.save_facts(json.loads((FIXTURE / "data" / "facts.json").read_text("utf-8")))

    def test_supply_chain_fact_never_says_signed(self):
        self.build_ok()
        line = re.search(r'<p class="supply">.*?</p>', self.read("security.html"), re.S)
        self.assertIsNotNone(line)
        self.assertNotIn("signed", line.group(0).lower())

    def test_claims_intro_precedes_first_claim(self):
        intro = "I label claims as an assessor would."
        self.edit("content/site.toml", "[copy]\n", f'[copy]\nclaims_intro = "{intro}"\n')
        self.build_ok()
        index = self.read("index.html")
        section = index.split('id="claims"', 1)[1]
        self.assertIn(f"<p>{intro}</p>", section)
        self.assertLess(section.index(intro), section.index('<ul class="claims">'))

    def test_claims_intro_absent_without_key(self):
        self.build_ok()
        section = self.read("index.html").split('id="claims"', 1)[1]
        body = section.split('<div class="section-body">', 1)[1].lstrip()
        self.assertTrue(body.startswith('<ul class="claims">'), body[:80])

    def career_sentence(self) -> str:
        index = self.read("index.html")
        match = re.search(r'<p class="career-line">([^<]*?\.) <span class="mark">', index)
        self.assertIsNotNone(match)
        return html.unescape(match.group(1))

    def test_career_line_is_a_sentence(self):
        self.build_ok()
        line = self.career_sentence()
        self.assertTrue(line.endswith("."))
        self.assertNotIn(" as ", line)

    def test_career_line_decade_is_computed(self):
        self.build_ok()
        self.assertTrue(self.career_sentence().startswith("More than twenty years in "))
        self.edit_collected("2012-12-06T18:00:00Z")
        self.build_ok()
        line = self.career_sentence()
        self.assertTrue(line.startswith("Working in "), line)
        self.assertNotIn("More than", line)
        self.edit_collected("2043-12-06T18:00:00Z")
        self.build_ok()
        self.assertTrue(self.career_sentence().startswith("More than forty years in "))

    def edit_collected(self, stamp: str) -> None:
        path = self.root / "data" / "facts.json"
        facts = json.loads(path.read_text(encoding="utf-8"))
        facts["collected_at"] = stamp
        path.write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8", newline="\n")

    def test_career_line_year_comes_from_content(self):
        self.edit("content/site.toml", "from = 2003", "from = 1999")
        self.build_ok()
        line = self.career_sentence()
        self.assertTrue(line.startswith("More than twenty years in "), line)
        self.assertIn("in 1999.", line)
        self.assertNotIn("2003", line)

    def test_career_field_falls_back_to_technology(self):
        self.build_ok()
        self.assertIn("years in technology, beginning in Example Corp Engineer in 2003.",
                      self.career_sentence())

    def test_career_field_comes_from_person(self):
        self.edit("content/site.toml", 'site_repo = "', 'field = "identity & PKI"\nsite_repo = "')
        self.build_ok()
        self.assertIn("years in identity & PKI, beginning in", self.career_sentence())
        self.assertIn("identity &amp; PKI", self.read("index.html"))

    def test_self_reported_mark_links_to_explainer(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertRegex(
            index,
            r'<span class="mark"><a href="/#self-reported">\(self-reported\)</a></span></p>',
        )

    def test_self_reported_explainer_present_once(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertEqual(index.count('id="self-reported"'), 1)
        self.assertIn(
            '<p class="note" id="self-reported">Everything in this section is self-reported: it '
            "comes from me, not from the repositories, so nothing on this site checks it.</p>",
            index,
        )

    def test_security_page_has_register_matrix_and_threat_models(self):
        self.edit("content/projects/demo-panel.toml", "Security notes", "Threat model")
        self.build_ok()
        page = self.read("security.html")
        self.assertIn('<h3 id="register-access">Access control</h3>', page)
        self.assertIn('<h3 id="register-audit">Audit and logging</h3>', page)
        self.assertIn('<span class="visually-hidden">Yes</span>', page)
        self.assertIn('<span class="visually-hidden">No</span>', page)
        self.assertIn("Enforced", page)
        self.assertIn("Unverified", page)
        threats = page.split('id="threat-models-h"')[1].split("</section>")[0]
        self.assertIn(">Threat model</a>", threats)

    def test_security_diagram_section_has_a_visible_heading(self):
        self.build_ok()
        page = self.read("security.html")
        self.assertIn('<section id="diagram" aria-labelledby="diagram-h" class="wide">', page)
        heading = re.search(r'<h2 id="diagram-h">([^<]*)</h2>', page).group(1)
        self.assertLessEqual(len(heading), 70)
        self.assertNotRegex(heading, r"\d")
        self.assertNotIn('aria-label="Trust boundary diagram"', page)

    def test_empty_security_sections_use_neutral_headings(self):
        facts = self.root / "data" / "facts.json"
        text = facts.read_text(encoding="utf-8")
        facts.write_text(
            re.sub(r'"controls": \{[^}]*\}', '"controls": {}', text),
            encoding="utf-8", newline="\n",
        )  # fmt: skip
        self.build_ok()
        page = self.read("security.html")
        self.assertIn('<h2 id="controls-h">Repository controls</h2>', page)
        self.assertIn('<h2 id="threat-models-h">Threat models</h2>', page)

    def test_security_sections_are_in_reading_order(self):
        self.build_ok()
        page = self.read("security.html")
        marks = (
            'id="top"',
            'id="statuses"',
            'id="register"',
            'id="threat-models"',
            'id="controls"',
            'id="diagram"',
        )
        positions = [page.index(m) for m in marks]
        self.assertEqual(positions, sorted(positions))

    def test_every_matrix_cell_has_exactly_one_control_class(self):
        self.build_ok()
        page = self.read("security.html")
        body = page.split('<table class="matrix">')[1].split("</table>")[0]
        cells = re.findall(r"<td([^>]*)>", body)
        self.assertTrue(cells)
        for attrs in cells:
            classes = re.search(r'class="([^"]*)"', attrs).group(1).split()
            self.assertEqual(len(set(classes) & {"ctl-yes", "ctl-no", "ctl-na"}), 1, attrs)

    def test_status_html_uses_fallback_glyph_and_class_for_every_status(self):
        glyphs = {
            "enforced": "■",
            "best_effort": "◧",
            "cosmetic": "□",
            "advisory": "▲",
            "intent": "◇",
            "unverified": "○",
        }
        self.assertEqual(set(glyphs), set(render.STATUS_INFO))
        for key, glyph in glyphs.items():
            html = render.status_html(key)
            self.assertIn(f'class="status status-{key}"', html)
            self.assertIn(f'<span aria-hidden="true">{glyph}</span>', html)
            self.assertNotIn("?", html)

    def test_security_legend_terms_carry_status_classes(self):
        self.build_ok()
        legend = self.read("security.html").split('id="statuses-h"')[1].split("</section>")[0]
        for key in render.STATUS_INFO:
            self.assertIn(f'<dt class="status status-{key}">', legend)

    def claim_rows(self, rel: str) -> dict[str, str]:
        rows = self.read(rel).split('<li class="claim" id="')[1:]
        return {row.split('"', 1)[0]: row.split("</li>")[0] for row in rows}

    def test_anchored_claim_renders_code_and_test_in_an_evidence_list(self):
        self.build_ok()
        row = self.claim_rows("projects/demo-panel.html")["claim-demo-panel-ws-gating"]
        self.assertIn('<p class="claim-text"><span class="status status-enforced">', row)
        self.assertIn('<dl class="evidence"><dt>Code</dt><dd><a href="https://github.com/', row)
        self.assertIn("<dt>Test</dt><dd><a href=", row)
        self.assertIn("<code>custom_components/<wbr>demo/<wbr>ws.py#L4-L12</code>", row)
        self.assertIn("<code>tests/<wbr>test_ws.py#L20-L30</code>", row)
        self.assertNotIn("evidence-scope", row)

    def test_claim_without_test_shows_plain_none(self):
        self.build_ok()
        row = self.claim_rows("projects/demo-panel.html")["claim-demo-panel-log-redaction"]
        self.assertIn(
            '<dt>Code</dt><dd class="none">none</dd><dt>Test</dt><dd class="none">none</dd></dl>',
            row,
        )
        self.assertNotIn('class="status', row.split('<dl class="evidence">')[1])
        self.assertIn('<p class="note">Scope: No test asserts this yet.</p>', row)

    def test_evidence_is_wrapped_in_one_rail(self):
        self.build_ok()
        project = self.claim_rows("projects/demo-panel.html")["claim-demo-panel-ws-gating"]
        self.assertIn('<div class="evidence-rail">\n<dl class="evidence">', project)
        self.assertTrue(project.rstrip().endswith("</dl>\n</div>"))
        register = self.claim_rows("security.html")["claim-demo-panel-ws-gating"]
        self.assertIn('<div class="evidence-rail">\n<p class="evidence-scope">', register)
        self.assertEqual(register.count('<div class="evidence-rail">'), 1)

    def test_claim_with_scope_and_verify_renders_two_notes_in_order(self):
        self.build_ok()
        row = self.claim_rows("projects/demo-panel.html")["claim-demo-panel-key-rotation"]
        notes = re.findall(r'<p class="note">([^<]*)</p>', row)
        self.assertEqual(
            notes,
            [
                "Scope: Rotation is not implemented.",
                "How it would be verified: "
                "A test would rotate a key and expect the old one refused.",
            ],
        )
        self.assertLess(row.index("Scope:"), row.index("How it would be verified"))
        self.assertLess(row.index("How it would be verified"), row.index("evidence-rail"))

    def test_unresolved_evidence_shows_path_and_not_resolved(self):
        facts = self.load_facts()
        del facts["repos"]["ha_int_demo"]["anchors"]["ws-gating.test"]
        self.save_facts(facts)
        self.build_ok()
        row = self.claim_rows("projects/demo-panel.html")["claim-demo-panel-ws-gating"]
        self.assertIn(
            "<dt>Test</dt><dd><code>tests/<wbr>test_ws.py</code> (not resolved)</dd>", row
        )

    def test_evidence_scope_line_appears_only_on_the_security_page(self):
        self.build_ok()
        row = self.claim_rows("security.html")["claim-demo-panel-ws-gating"]
        sha = self.load_facts()["repos"]["ha_int_demo"]["sha"][:7]
        scope = (
            '<p class="evidence-scope"><a href="/projects/demo-panel.html">Demo Panel</a>'
            f" at <code>{sha}</code></p>\n<dl"
        )
        self.assertIn(scope, row)
        self.assertNotIn("evidence-scope", self.read("projects/demo-panel.html"))

    def test_project_header_values_are_code(self):
        self.build_ok()
        html = self.read("projects/demo-panel.html")
        head = html.split('<header class="project-head"', 1)[1].split("</header>", 1)[0]
        self.assertIn('<dl class="scope">', head)
        sha = self.load_facts()["repos"]["ha_int_demo"]["sha"][:7]
        self.assertRegex(head, r"<dt>Repository</dt><dd><a [^>]*><code>ha_int_demo</code></a></dd>")
        self.assertRegex(head, r"<dt>Release</dt><dd><a [^>]*><code>[^<]+</code></a></dd>")
        self.assertRegex(head, rf"<dt>Pinned commit</dt><dd><a [^>]*><code>{sha}</code></a></dd>")

    def test_derived_from_renders_backticks_as_code(self):
        self.edit(
            "content/projects/demo-panel.toml",
            'tier = "featured"\n',
            'tier = "featured"\nupstream_ref = "Home Assistant core `cast` module"\n',
        )
        self.build_ok()
        head = self.read("projects/demo-panel.html").split("</header>", 2)[1]
        self.assertIn(
            '<dt>Derived from</dt><dd class="derived">Home Assistant core <code>cast</code> module',
            head,
        )
        self.assertNotIn("`", head)

    def test_security_page_without_threat_models_says_so(self):
        self.build_ok()
        self.assertIn("No threat models are published yet.", self.read("security.html"))

    def test_reason_text_covers_every_exclude_reason(self):
        self.assertEqual(set(render_policy.REASON_TEXT), content.EXCLUDE_REASONS)

    def test_reason_text_has_no_em_dash_or_digits(self):
        for reason, sentence in render_policy.REASON_TEXT.items():
            with self.subTest(reason=reason):
                self.assertNotIn(chr(0x2014), sentence)
                self.assertNotRegex(sentence, r"\d")
                self.assertTrue(sentence.endswith("."))

    def test_excluded_row_shows_sentence_and_code(self):
        self.build_ok()
        page = self.read("method.html")
        sentence = render_policy.REASON_TEXT["scaffold"]
        self.assertIn(
            '<th scope="row"><code>ha_int_scratch</code></th>'
            f"<td>{sentence} <code>scaffold</code></td>",
            page,
        )

    def test_auth_bypass_sentence_exact(self):
        self.assertEqual(
            render_policy.REASON_TEXT["auth-bypass"],
            "Publishes its web UI on a direct host port that does not go through Home Assistant "
            "sign-in, so it is not shown here.",
        )

    def test_verify_recipe_fetches_listed_files_before_checking(self):
        self.build_ok()
        page = self.read("method.html")
        self.assertIn("while read -r f", page)
        self.assertLess(page.index("while read -r f"), page.index("sha256sum -c SHA256SUMS"))
        self.assertLess(
            page.index("gh attestation verify"), page.index("while read -r f")
        )

    def verify_recipe(self):
        self.build_ok()
        page = self.read("method.html")
        block = page.split("<pre><code>", 1)[1].split("</code></pre>", 1)[0]
        return html.unescape(block)

    def test_verify_recipe_fails_closed(self):
        recipe = self.verify_recipe()
        steps = recipe.replace(" \\\n", " ").split("\n")
        for line in steps[:-1]:
            if line.startswith(("(awk ", "  curl", "done")) and "grep" not in line:
                continue
            self.assertTrue(line.endswith("&&"), line)
        self.assertIn("|| exit 1", recipe)
        fetch = recipe.index("curl -fsS --create-dirs")
        self.assertLess(recipe.index("--deny-self-hosted-runners &&"), fetch)
        self.assertLess(recipe.index("grep -Eq"), fetch)
        self.assertLess(recipe.index("done) &&"), recipe.index("sha256sum -c"))
        self.assertTrue(recipe.rstrip().endswith("sha256sum -c SHA256SUMS"))

    def test_verify_recipe_fetch_loop_runs_in_a_subshell(self):
        # zsh runs the last part of a pipeline in the current shell, so an
        # unwrapped "|| exit 1" would close the reader's terminal on a failed fetch.
        recipe = self.verify_recipe()
        loop = recipe.index("(awk '{print $2}' SHA256SUMS | while read -r f; do")
        self.assertLess(loop, recipe.index("|| exit 1"))
        self.assertLess(recipe.index("|| exit 1"), recipe.index("done) &&"))

    def test_verify_recipe_describes_the_path_check_it_runs(self):
        self.build_ok()
        page = self.read("method.html")
        self.assertIn("starts with <code>/</code>", page)
        self.assertIn("contains a backslash or a colon", page)
        self.assertIn("has a <code>..</code> component", page)
        self.assertNotIn("is absolute or contains", page)

    def test_verify_recipe_refuses_unsafe_listed_paths(self):
        recipe = self.verify_recipe()
        pattern = re.search(r"grep -Eq '([^']+)'", recipe).group(1)
        for bad in ("/etc/passwd", "../x", "a/../x", "a/..", "..", "C:x", "a\\b"):
            self.assertRegex(bad, pattern)
        for good in ("index.html", "static/site.css", ".nojekyll", "a/b..c", "projects/x.html"):
            self.assertNotRegex(good, pattern)

    def test_verify_recipe_explains_scope(self):
        self.build_ok()
        page = self.read("method.html")
        self.assertIn("in an empty folder with a signed-in <code>gh</code> CLI", page)
        self.assertIn("<code>deploy.yml</code> on the <code>main</code> branch", page)
        self.assertIn("GitHub-hosted runners", page)
        self.assertIn("does not prove that the prose is true", page)

    def test_verify_recipe_pins_source_ref(self):
        self.build_ok()
        page = self.read("method.html")
        self.assertIn("--source-ref refs/heads/main", page)
        self.assertIn("--deny-self-hosted-runners", page)

    def test_method_page_has_verification_commands_and_authorship(self):
        self.build_ok()
        page = self.read("method.html")
        self.assertIn(
            "gh attestation verify SHA256SUMS --repo trooperthorn/trooperthorn.github.io", page
        )
        self.assertIn("sha256sum -c SHA256SUMS", page)
        self.assertIn("<code>ha_int_scratch</code>", page)
        self.assertIn("Commit authorship is counted by author name pattern", page)
        self.assertIn('id="authorship-h"', page)

    def posture_section(self) -> str:
        page = self.read("method.html")
        match = re.search(r'<section id="site-posture".*?</section>', page, re.S)
        self.assertIsNotNone(match)
        return match.group(0)

    def posture_codes(self) -> list[str]:
        found = re.findall(r"<code>(.*?)</code>", self.posture_section())
        return [html.unescape(c) for c in found]

    def test_site_posture_has_the_fixed_heading(self):
        self.build_ok()
        self.assertIn(
            '<h2 id="site-posture-h">The build enforces the page policy, and GitHub Pages '
            "limits what a static site can send</h2>",
            self.posture_section(),
        )

    def test_site_posture_csp_matches_gate_constant(self):
        self.build_ok()
        codes = self.posture_codes()
        self.assertIn(htmlrules.CSP_VALUE, codes)

    def test_site_posture_referrer_matches_gate_constant(self):
        self.build_ok()
        codes = self.posture_codes()
        self.assertIn(htmlrules.REFERRER_VALUE, codes)

    def test_site_posture_states_no_hsts_header(self):
        self.build_ok()
        text = self.posture_section()
        self.assertIn("Pages sends no <code>Strict-Transport-Security</code> header", text)
        self.assertIn("permanent redirect to https", text)

    def test_site_posture_never_mentions_preload(self):
        self.build_ok()
        self.assertNotIn("preload", self.posture_section().lower())

    def test_frame_ancestors_said_once_on_method_page(self):
        self.build_ok()
        self.assertEqual(self.read("method.html").count("frame-ancestors"), 1)

    def test_site_posture_names_only_existing_gates(self):
        self.build_ok()
        pattern = r"What the gates and continuous integration check</h3>\n<ul>(.*?)</ul>"
        items = re.search(pattern, self.posture_section(), re.S)
        self.assertIsNotNone(items)
        names = re.findall(r"<li><code>([A-Z]+(?:-[A-Z]+)*)</code>", items.group(1))
        self.assertGreaterEqual(len(names), 5)
        source = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "tools").rglob("*.py"))
        for name in names:
            self.assertIn(f'"{name}"', source, name)

    def test_ai_disclosure_off_hides_process_and_authorship(self):
        self.edit("content/site.toml", 'disclosure = "process"', 'disclosure = "off"')
        self.build_ok()
        index = self.read("index.html")
        method = self.read("method.html")
        project = self.read("projects/demo-panel.html")
        for page in (index, method):
            self.assertNotIn('id="how"', page)
            self.assertNotIn('id="how-h"', page)
        self.assertNotIn('id="authorship"', method)
        self.assertNotIn('id="authorship-h"', method)
        self.assertNotIn("/method.html#authorship", index)
        self.assertNotIn("<dt>Commit authorship</dt>", project)

    def test_ai_disclosure_process_shows_process_and_authorship(self):
        self.build_ok()
        index = self.read("index.html")
        method = self.read("method.html")
        self.assertIn('id="how-h"', index)
        self.assertIn('<section id="authorship" aria-labelledby="authorship-h">', method)
        self.assertIn('id="authorship-h"', method)
        self.assertIn("<dt>Commit authorship</dt>", self.read("projects/demo-panel.html"))

    def test_404_uses_root_absolute_links_only(self):
        self.build_ok()
        collector = LinkCollector()
        collector.feed(self.read("404.html"))
        for _, value in collector.links:
            self.assertTrue(value.startswith(("/", "#", "https://")), value)


class HomeLayoutTest(SiteCase):
    real_site = TitleTest.real_site

    def featured_row(self) -> str:
        index = self.read("index.html")
        return index.split('<article class="row">')[1].split("</article>")[0]

    def test_cover_puts_words_and_evidence_on_two_sides_of_the_boundary(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertRegex(index, r'<a class="button" href="https://www\.linkedin\.com/')
        marks = ('class="cover-said"', 'class="cover-line"', 'class="cover-shown"', 'id="about"')
        positions = [index.index(m) for m in marks]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(len(re.findall(r"<h1[\s>]", index)), 1)

    def test_register_map_counts_match_the_claims(self):
        self.build_ok()
        for name in ("index.html", "security.html"):
            page = self.read(name)
            rows = page.split('<ul class="register-map">', 1)[1].split("</ul>", 1)[0]
            rows = [r for r in rows.split("<li>") if r]
            self.assertEqual(len(rows), 2, name)
            access, audit = rows
            self.assertIn('href="/security.html#register-access"', access)
            self.assertIn('>1</span> of <span class="num">1</span> enforced', access)
            self.assertEqual(access.count('class="tick status-enforced"'), 1)
            self.assertIn('>0</span> of <span class="num">2</span> enforced', audit)
            self.assertEqual(audit.count('class="tick status-intent"'), 2)
            self.assertIn(": 2 intent</span>", audit)
            key = page.split('<ul class="map-key">', 1)[1].split("</ul>", 1)[0]
            self.assertIn('<span class="num">1</span> enforced', key)
            self.assertIn('<span class="num">2</span> intent', key)

    FOCUS = 'focus = ["Alpha term", "Beta term"]\n'

    def test_focus_terms_are_metadata_only(self):
        self.edit("content/site.toml", 'site_repo = "trooperthorn.github.io"\n',
                  'site_repo = "trooperthorn.github.io"\n' + self.FOCUS)
        self.build_ok()
        index = self.read("index.html")
        self.assertIn('<meta itemprop="knowsAbout" content="Alpha term">', index)
        self.assertEqual(index.count("Alpha term"), 1)

    GITHUB = 'github = "https://github.com/trooperthorn/"' + chr(10)

    def with_github_and_focus(self) -> str:
        self.edit("content/site.toml", 'email = "', self.GITHUB + 'email = "')
        self.edit("content/site.toml", 'site_repo = "trooperthorn.github.io"' + chr(10),
                  'site_repo = "trooperthorn.github.io"' + chr(10) + self.FOCUS)
        self.build_ok()
        return self.read("index.html")

    def test_index_main_is_profile_page(self):
        self.build_ok()
        self.assertIn(
            '<main id="main" itemscope itemtype="https://schema.org/ProfilePage">',
            self.read("index.html"),
        )

    def test_other_pages_main_has_no_itemscope(self):
        self.build_ok()
        others = [p for p in self.html_files() if p != self.dist / "index.html"]
        self.assertTrue(others)
        for path in others:
            text = path.read_text(encoding="utf-8")
            self.assertIn('<main id="main">', text, path.name)
            self.assertNotIn("itemscope", text, path.name)

    def test_hero_is_person_main_entity(self):
        index = self.with_github_and_focus()
        self.assertIn(
            '<section class="hero" aria-labelledby="top" itemprop="mainEntity" itemscope '
            'itemtype="https://schema.org/Person">',
            index,
        )
        self.assertIn('<meta itemprop="alternateName" content="trooperthorn">', index)
        self.assertIn('<link itemprop="url" href="https://trooperthorn.github.io/">', index)

    def test_person_name_and_job_title_itemprops(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertIn('<h1 id="top" itemprop="name">Pat Example</h1>', index)
        self.assertIn('<p class="role" itemprop="jobTitle">Solutions Architect</p>', index)
        self.assertIn('<p class="pitch" itemprop="description">', index)

    def test_same_as_links_have_rel_me(self):
        index = self.with_github_and_focus()
        self.assertRegex(
            index,
            r'<a class="button" href="https://www\.linkedin\.com/in/example" rel="me" '
            r'itemprop="sameAs">LinkedIn</a>',
        )
        self.assertIn('<link itemprop="sameAs" href="https://github.com/trooperthorn/">', index)

    def test_same_as_only_inside_person_scope(self):
        index = self.with_github_and_focus()
        hero_end = index.index("</section>", index.index('class="hero"'))
        contact = index[index.index('id="contact"'):]
        self.assertEqual(index[:hero_end].count('itemprop="sameAs"'), 2)
        self.assertNotIn("sameAs", index[hero_end:])
        self.assertIn('rel="me"', contact)
        self.assertEqual(contact.count('rel="me"'), 2)

    def test_no_script_elements_anywhere(self):
        self.with_github_and_focus()
        self.assertEqual(check.run_post(self.root, strict=True), [])
        for path in self.html_files():
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("<script", text, path.name)
            self.assertNotIn("application/ld+json", text, path.name)

    def test_no_rel_me_link_in_head(self):
        index = self.with_github_and_focus()
        head = index[: index.index("</head>")]
        self.assertNotIn("rel=\"me\"", head)
        self.assertNotIn("itemprop", head)

    def test_knows_about_matches_focus_terms(self):
        index = self.with_github_and_focus()
        found = re.findall(r'<meta itemprop="knowsAbout" content="([^"]*)">', index)
        self.assertEqual(found, ["Alpha term", "Beta term"])

    def test_github_contact_absent_when_key_absent(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertNotIn("github.com/trooperthorn/\"", index)
        self.assertNotIn(">GitHub</a>", index)

    def test_pitch_leads_with_identity(self):
        pitch = self.real_site()["copy"]["pitch"]
        self.assertTrue(pitch.startswith("I design identity and authentication systems"))

    def test_pitch_names_all_five_sectors(self):
        pitch = self.real_site()["copy"]["pitch"]
        for sector in ("government agencies", "defense contractors", "financial services",
                       "healthcare", "enterprise"):
            self.assertIn(sector, pitch)

    def test_index_section_order(self):
        self.build_ok()
        index = self.read("index.html")
        ids = re.findall(r'<section id="([a-z]+)"', index)
        self.assertEqual(ids, ["about", "work", "claims", "how", "contact"])
        self.assertLess(index.index('class="hero"'), index.index('<section id="about"'))

    def test_nav_labels_and_targets(self):
        self.build_ok()
        index = self.read("index.html")
        header = index.split("</header>")[0]
        nav = re.findall(r'<li><a href="([^"]*)"[^>]*>([^<]*)</a></li>', header)
        self.assertEqual(
            nav,
            [("/#about", "Experience"), ("/#work", "Work"), ("/security.html", "Evidence"),
             ("/#contact", "Contact")],
        )  # fmt: skip

    def test_how_section_text_unchanged(self):
        out = Path(self._tmp.name) / "real-dist"
        self.assertEqual(run_build(REPO, "--out", str(out)), (0, []))
        index = (out / "index.html").read_text(encoding="utf-8")
        how = index.split('<section id="how"')[1].split("</section>")[0]
        paragraph = html.unescape(re.search(r"<p>(.*?)</p>", how, re.S).group(1))
        disclosure = self.real_site()["copy"]["how_i_build"]
        self.assertTrue(paragraph.startswith(disclosure), paragraph)
        self.assertEqual(
            paragraph[len(disclosure):].strip(),
            '<a href="/method.html#authorship">Authorship totals</a>',
        )

    def test_authorship_link_still_on_index(self):
        out = Path(self._tmp.name) / "real-dist"
        self.assertEqual(run_build(REPO, "--out", str(out)), (0, []))
        index = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="/method.html#authorship">Authorship totals</a>', index)

    def test_print_resume_line_present_without_two_page(self):
        self.build_ok()
        index = self.read("index.html")
        line = '<p class="note print-hide">Need a resume? Print this page or save it as a PDF.</p>'
        self.assertIn(line, index.split('<div class="cover-said">')[1].split("</div>")[0])
        self.assertEqual(index.count(line), 1)
        self.assertNotRegex(index.lower(), r"two[- ]page")

    def test_about_paragraphs_no_generalisation_about_other_integrations(self):
        about = [p for p in self.real_site()["copy"]["about"]]
        self.assertTrue(about[0].startswith("I reason in NIST SP 800-53 control families"))
        self.assertNotIn("volunteers", " ".join(about))
        out = Path(self._tmp.name) / "real-dist"
        self.assertEqual(run_build(REPO, "--out", str(out)), (0, []))
        index = (out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("volunteers", index)

    def test_about_does_not_repeat_army_rollout(self):
        out = Path(self._tmp.name) / "real-dist"
        self.assertEqual(run_build(REPO, "--out", str(out)), (0, []))
        index = (out / "index.html").read_text(encoding="utf-8")
        about = index.split('<section id="about"')[1].split("<p>")[1].split("</p>")[0]
        self.assertNotIn("smart card PKI rollout", about)

    def real_index(self) -> str:
        out = Path(self._tmp.name) / "real-dist"
        self.assertEqual(run_build(REPO, "--out", str(out)), (0, []))
        return (out / "index.html").read_text(encoding="utf-8")

    def about_section(self, index: str) -> str:
        return index.split('<section id="about"', 1)[1].split("</section>", 1)[0]

    def test_experience_leads_with_leadership_then_career_then_expertise(self):
        about = self.about_section(self.real_index())
        marks = (
            '<dl class="leadership spec">', '<ol class="record">', '<dl class="expertise spec">',
        )  # fmt: skip
        positions = [about.index(m) for m in marks]
        self.assertEqual(positions, sorted(positions))
        expertise = about.split(marks[2], 1)[1].split("</dl>", 1)[0]
        labels = re.findall(r"<dt>([^<]*)</dt>", expertise)
        self.assertEqual(labels, ["Domains", "Frameworks", "Sectors", "Talks"])

    def test_leadership_claims_no_team_and_no_job_search(self):
        """Sean confirmed program, briefing, and audit or incident work, not leading people."""
        index = html.unescape(self.real_index()).lower()
        for phrase in ("my team", "a team", "team of", "direct reports", "managed people"):
            self.assertNotIn(phrase, index)
        for phrase in ("ciso", "chief information security", "open to work", "seeking"):
            self.assertNotIn(phrase, index)

    def test_talks_sentence_exact(self):
        about = self.about_section(self.real_index())
        talks = about.split("<dt>Talks</dt><dd>", 1)[1].split("</dd>", 1)[0]
        self.assertEqual(
            talks,
            "I have given talks and presentations on Zero Trust, cybersecurity, identity and "
            "access management, security architecture and incident response.",
        )

    def test_no_certification_or_clearance_words(self):
        # The crosswalk link says it is not a certification; nothing else may use the word.
        text = self.real_index().lower().replace("(documentation, not a certification)", "")
        self.assertNotIn("clearance", text)
        self.assertEqual(re.findall(r"certif(?!icate)\w*", text), [])

    def test_career_renders_as_ordered_record(self):
        self.build_ok()
        about = self.about_section(self.read("index.html"))
        self.assertNotIn('<ul class="career">', about)
        self.assertRegex(
            about,
            r'<ol class="record"><li><p class="years num">2003 to 2010</p>'
            r'<div><p class="post"><strong>Engineer</strong>, Example Corp</p>',
        )
        self.assertIn('<p class="years num">2010 to present</p>', about)

    def test_self_reported_note_opens_the_experience_section(self):
        self.build_ok()
        about = self.about_section(self.read("index.html"))
        body = about.split('<div class="section-body">', 1)[1].lstrip()
        self.assertTrue(body.startswith('<p class="note" id="self-reported">'), body[:80])
        self.assertLess(about.index('id="self-reported"'), about.index('<ol class="record">'))

    def test_self_reported_explainer_still_present_once(self):
        index = self.real_index()
        self.assertEqual(index.count('id="self-reported"'), 1)
        self.assertEqual(index.count('<p class="note" id="self-reported">'), 1)

    def test_army_note_is_a_sentence(self):
        index = self.real_index()
        self.assertIn("I served two deployments and led a smart card PKI rollout.", index)
        self.assertNotIn("Including two deployments", index)

class HeadingsTest(SiteCase):
    def test_content_headings_replace_labels_and_keep_ids(self):
        self.build_ok()
        page = self.read("projects/demo-panel.html")
        self.assertIn('<h2 id="problem-h">A serial-only panel needs a safe reader</h2>', page)
        claims = "Each claim names its code, and its test where one exists"
        self.assertIn(f'<h2 id="claims-h">{claims}</h2>', page)
        self.assertIn('<section id="limits" aria-labelledby="limits-h">', page)
        self.assertIn("read through <code>ws</code></h2>", page)
        self.assertNotIn("The problem", page)
        index = self.read("index.html")
        work = "The featured project shows the method end to end"
        self.assertIn(f'<h2 id="work-h">{work}</h2>', index)
        self.assertIn('<h2 id="about-h">Identity work shapes how I write software</h2>', index)
        self.assertIn('<section id="work"', index)

    def test_every_section_uses_its_content_heading(self):
        self.build_ok()
        page = self.read("projects/demo-panel.html")
        self.assertIn('<h2 id="built-h">I built a reader task with an allowlist</h2>', page)
        self.assertIn('<h2 id="decisions-h">I chose serial over a network path</h2>', page)
        index = self.read("index.html")
        self.assertIn('<h2 id="contact-h">You can reach me by email</h2>', index)
        self.assertIn('<h2 id="how-h">Agents draft and I review</h2>', index)

    def test_project_without_a_required_heading_fails_the_build(self):
        self.edit(
            "content/projects/demo-panel.toml",
            'problem = "A serial-only panel needs a safe reader"\n',
            "",
        )
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("SCHEMA content/projects/demo-panel.toml"), lines)
        self.assertIn("headings.problem", lines[0])
        self.assertFalse(self.dist.exists())

    def test_fixed_headings_are_statements(self):
        self.build_ok()
        page = self.read("projects/demo-panel.html")
        self.assertIn('id="evidence-h">Every count here is read from', page)
        self.assertIn('id="code-h">The repository and its linked documents are public', page)
        security = self.read("security.html")
        self.assertIn('id="statuses-h">Each status defines what a claim does', security)


class NavCurrentTest(SiteCase):
    def test_each_inner_page_marks_its_section_in_the_nav(self):
        self.build_ok()
        for page in self.html_files():
            rel = page.relative_to(self.dist).as_posix()
            text = self.read(rel)
            found = re.findall(r'aria-current="(\w+)">([^<]*)</a>', text)
            if rel == "security.html":
                want = [("page", "Evidence")]
            elif rel == "method.html":
                want = [("true", "Evidence")]
            elif rel.startswith("projects/"):
                want = [("true", "Work")]
            else:
                want = []
            self.assertEqual(found, want, rel)

class BrandRoleTest(SiteCase):
    def test_brand_role_from_person_role(self):
        self.build_ok()
        for rel in ("index.html", "method.html"):
            self.assertIn(
                '<a class="brand" href="/">Pat Example '
                '<span class="brand-role">Solutions Architect</span></a>',
                self.read(rel),
            )
        self.edit("content/site.toml", 'role = "Solutions Architect"', f'role = "Role {XSS}"')
        self.build_ok()
        page = self.read("index.html")
        self.assertIn(f'<span class="brand-role">Role {html.escape(XSS)}</span>', page)
        self.assertNotIn(f'<span class="brand-role">Role {XSS}', page)


class MethodSpecListTest(SiteCase):
    def test_method_renders_spec_list(self):
        self.build_ok()
        page = self.read("method.html")
        self.assertIn(
            '<dl class="spec"><dt>Source</dt><dd>Facts come from public repositories.</dd></dl>',
            page,
        )
        self.assertNotIn('id="collection"', page)
        self.assertNotIn('href="#collection"', page)

    def test_method_text_verbatim_from_content(self):
        text = "Plain words, and a *fact*: it ships."
        self.edit(
            "content/site.toml",
            'text = "Facts come from public repositories."',
            f'text = "{text}"',
        )
        self.build_ok()
        rendered = "<dd>Plain words, and a <em>fact</em>: it ships.</dd>"
        self.assertIn(rendered, self.read("method.html"))
        self.edit("content/site.toml", f'text = "{text}"', 'text = "Facts <b> come."')
        self.build_ok()
        self.assertIn("<dd>Facts &lt;b&gt; come.</dd>", self.read("method.html"))


class KickerTocTest(SiteCase):
    INDEX_KICKERS = {
        "about": "Experience", "work": "Selected work", "claims": "Security claims",
        "how": "Governance", "contact": "Contact",
    }

    def test_kicker_precedes_each_index_h2(self):
        self.build_ok()
        index = self.read("index.html")
        for ident, label in self.INDEX_KICKERS.items():
            self.assertIn(
                f'<section id="{ident}" aria-labelledby="{ident}-h">\n<div class="section-head">\n'
                f'<p class="kicker">{label}</p>\n<h2 id="{ident}-h">',
                index,
                ident,
            )

    def test_kickers_are_not_headings(self):
        self.build_ok()
        for page in self.html_files():
            text = page.read_text(encoding="utf-8")
            for kicker in re.findall(r'<p class="kicker">[^<]*</p>', text):
                self.assertNotRegex(kicker, r"<h[1-6]")
            self.assertNotRegex(text, r'<h[1-6][^>]*class="kicker"')
            self.assertNotIn('role="heading"', text)

    def test_project_kickers_precede_their_headings(self):
        self.build_ok()
        page = self.read("projects/demo-panel.html")
        for ident, label in (
            ("problem", "Problem"), ("built", "Built"), ("claims", "Claims"),
            ("limits", "Known limits"), ("evidence", "Evidence"), ("code", "Code"),
        ):
            self.assertIn(f'<p class="kicker">{label}</p>\n<h2 id="{ident}-h">', page, ident)

    def toc_pages(self) -> list[str]:
        return ["method.html", "security.html"] + [
            p.relative_to(self.dist).as_posix()
            for p in sorted((self.dist / "projects").glob("*.html"))
            if p.name != "index.html"
        ]

    def test_toc_links_resolve_to_section_ids(self):
        self.build_ok()
        for rel in self.toc_pages():
            text = self.read(rel)
            toc = re.findall(r'<nav class="toc" aria-label="On this page">(.*?)</nav>', text, re.S)
            self.assertEqual(len(toc), 1, rel)
            hrefs = re.findall(r'href="#([^"]+)"', toc[0])
            self.assertTrue(hrefs, rel)
            for ident in hrefs:
                self.assertIn(f'<section id="{ident}"', text, f"{rel} #{ident}")

    def test_toc_lists_only_rendered_sections(self):
        self.build_ok()
        text = self.read("method.html")
        toc = text.split('<nav class="toc"', 1)[1].split("</nav>", 1)[0]
        listed = re.findall(r'href="#([^"]+)"', toc)
        rendered = re.findall(r'<section id="([^"]+)"', text)
        self.assertEqual(listed, rendered)

    def test_toc_absent_on_index(self):
        self.build_ok()
        self.assertNotIn('class="toc"', self.read("index.html"))
        self.assertNotIn('class="toc"', self.read("projects/index.html"))


class EscapingTest(SiteCase):
    def test_script_in_content_and_facts_is_escaped_in_every_page(self):
        self.edit("content/site.toml", 'name = "Pat Example"', f'name = "Pat {XSS}"')
        self.edit("content/site.toml", 'role = "Solutions Architect"', f'role = "Role {XSS}"')
        self.edit("content/site.toml", "careful", f"careful {XSS}")
        self.edit("content/site.toml", "Agents draft", f"{XSS} Agents draft")
        self.edit("content/site.toml", "First paragraph.", f"First {XSS}")
        self.edit("content/site.toml", "Facts come from", f"{XSS} Facts come from")
        self.edit("content/site.toml", 'role = "Engineer"', f'role = "Eng {XSS}"')
        self.edit("content/site.toml", 'org = "Example Corp"', f'org = "Org {XSS}"')
        self.edit("content/site.toml", 'note = "Self-reported."', f'note = "Note {XSS}"')
        self.edit("content/site.toml", "pat@example.com", f"pat{XSS}@example.com")
        self.edit("content/site.toml", 'in/example"\nemail', f'in/example?{XSS}"\nemail')
        panel = "content/projects/demo-panel.toml"
        self.edit(panel, 'title = "Demo Panel"', f'title = "Panel {XSS}"')
        self.edit(panel, "A reader task", f"{XSS} A reader task")
        self.edit(panel, "Only one panel", f"{XSS} Only one panel")
        self.edit(panel, "The panel has no", f"{XSS} The panel has no")
        self.edit(panel, "It shows serial", f"{XSS} It shows serial")
        self.edit(panel, "Logs are meant", f"{XSS} Logs are meant")
        self.edit(panel, "No test asserts", f"{XSS} No test asserts")
        self.edit(panel, "Main panel view", f"View {XSS}")
        self.edit(panel, "Why serial", f"Serial {XSS}")
        self.edit("content/projects/demo-fork.toml", 'title = "Demo Fork"', f'title = "Fork {XSS}"')
        self.edit("content/projects/demo-fork.toml", "A fork that", f"{XSS} A fork that")
        facts = self.load_facts()
        demo = facts["repos"]["ha_int_demo"]
        demo["release"]["tag"] = f"v1{XSS}"
        demo["license_holders"].append(f"Holder {XSS}")
        demo["quality"] = {"done": 1, "exempt": 0, "todo": 0}
        demo["tests"]["method"] = f"method {XSS}"
        demo["release"]["assets"][1]["name"] = f"asset{XSS}"
        facts["repos"]["ha_int_demo_fork"]["fork"]["parent"] = f"up/{XSS}"
        facts["collected_at"] = f"2026-12-06{XSS}"
        self.save_facts(facts)
        code, lines = run_build(self.root)
        self.assertEqual(code, 0, lines)
        text = ""
        for path in self.html_files():
            body = path.read_text(encoding="utf-8")
            self.assertNotIn("<script", body, path.name)
            self.assertNotIn("alert(1)</", body, path.name)
            text += body
        for fragment in ("Panel ", "Pat ", "Role ", "Fork ", "Holder ", "method ", "asset"):
            self.assertIn(fragment + ESCAPED_XSS.split("alert")[0], text, fragment)
        self.assertIn(ESCAPED_XSS, self.read("index.html"))
        self.assertIn(ESCAPED_XSS, self.read("security.html"))
        self.assertIn(ESCAPED_XSS, self.read("method.html"))
        self.assertIn(ESCAPED_XSS, self.read("projects/demo-panel.html"))

    def test_site_url_with_markup_is_escaped_in_attributes(self):
        self.edit(
            "content/site.toml",
            'site_url = "https://trooperthorn.github.io"',
            'site_url = "https://trooperthorn.github.io/\\"><script>"',
        )
        self.build_ok()
        for path in self.html_files():
            self.assertNotIn("<script", path.read_text(encoding="utf-8"), path.name)

    def test_unresolved_token_fails_the_build_and_leaves_no_dist(self):
        self.edit("content/site.toml", "{n:agg.shown_repos}", "{n:agg.nothing}")
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith("TOKEN ") for line in lines), lines)
        self.assertFalse(self.dist.exists())

    def test_javascript_url_from_facts_is_not_linked(self):
        facts = self.load_facts()
        facts["repos"]["ha_int_demo"]["html_url"] = "javascript:alert(1)"
        self.save_facts(facts)
        self.build_ok()
        for path in self.html_files():
            self.assertNotIn("javascript:", path.read_text(encoding="utf-8"), path.name)


class SafetyTest(SiteCase):
    def test_unreviewed_and_unlisted_images_are_not_published(self):
        stray = self.root / "data" / "images" / "ha_int_demo" / "internal.png"
        stray.write_bytes(b"x")
        gone = self.root / "data" / "images" / "dropped_repo" / "a.png"
        gone.parent.mkdir(parents=True)
        gone.write_bytes(b"x")
        self.build_ok()
        self.assertFalse((self.dist / "images" / "ha_int_demo" / "internal.png").exists())
        self.assertFalse((self.dist / "images" / "dropped_repo").exists())
        self.assertIn("images/ha_int_demo/Screenshots/main-ui.png", self.read("SHA256SUMS"))

    def test_image_marked_unreviewed_is_not_published(self):
        self.edit("content/projects/demo-panel.toml", "reviewed = true", "reviewed = false")
        self.build_ok()
        self.assertFalse((self.dist / "images").exists())
        self.assertNotIn("images/", self.read("SHA256SUMS"))

    def test_refuses_output_folder_that_is_a_repository_or_the_root(self):
        self.dist.mkdir()
        (self.dist / ".nojekyll").write_text("", encoding="utf-8")
        (self.dist / ".git").mkdir()
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue((self.dist / ".git").is_dir())
        (self.root / ".nojekyll").write_text("", encoding="utf-8")
        code, lines = run_build(self.root, "--out", ".")
        self.assertEqual(code, 1)
        self.assertTrue((self.root / "content").is_dir())

    def test_facts_url_on_a_host_outside_the_allowlist_is_not_linked(self):
        facts = self.load_facts()
        facts["repos"]["ha_int_demo"]["html_url"] = "https://evil.example/x"
        self.save_facts(facts)
        self.build_ok()
        for path in self.html_files():
            self.assertNotIn("evil.example", path.read_text(encoding="utf-8"), path.name)

    def test_attestation_command_uses_the_site_handle(self):
        facts = self.load_facts()
        del facts["repos"]["ha_int_demo"]["html_url"]
        self.save_facts(facts)
        self.edit("content/site.toml", 'handle = "trooperthorn"', 'handle = "someoneelse"')
        self.build_ok()
        page = self.read("projects/demo-panel.html")
        self.assertIn("--repo someoneelse/ha_int_demo", page)
        self.assertNotIn("--repo trooperthorn/", page)


class PromoteTest(SiteCase):
    def test_promoted_project_takes_the_slot_when_every_path_exists(self):
        self.add_new_project({"docs/security.md": True, "docs/threat-model.md": True})
        self.build_ok()
        self.assertTrue((self.dist / "projects" / "demo-new.html").is_file())
        self.assertFalse((self.dist / "projects" / "demo-panel.html").exists())
        index = self.read("index.html")
        self.assertIn('href="/projects/demo-new.html"', index)
        self.assertIn("<caption>Integrations</caption>", self.read("projects/index.html"))
        self.assertEqual(check.run_post(self.root), [])
        page = self.read("projects/demo-new.html")
        self.assertIn('<h2 id="problem-h">A second example shows how promotion works</h2>', page)

    def test_promoted_project_without_headings_fails_the_build(self):
        self.add_new_project({"docs/security.md": True, "docs/threat-model.md": True})
        self.edit(
            "content/projects/demo-new.toml",
            'problem = "A second example shows how promotion works"\n',
            "",
        )
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("SCHEMA content/projects/demo-new.toml"), lines)
        self.assertIn("headings.problem", lines[0])

    def test_nothing_changes_when_a_path_is_missing(self):
        self.add_new_project({"docs/security.md": True, "docs/threat-model.md": False})
        self.build_ok()
        self.assertTrue((self.dist / "projects" / "demo-panel.html").is_file())
        self.assertFalse((self.dist / "projects" / "demo-new.html").exists())

    def test_nothing_changes_when_a_path_is_absent_from_facts(self):
        self.add_new_project({"docs/security.md": True})
        self.build_ok()
        self.assertFalse((self.dist / "projects" / "demo-new.html").exists())

    def test_apply_promotions_swaps_slots_without_changing_its_input(self):
        projects = {
            "a": {"repo": "ra", "tier": "featured", "order": 2, "kind": "app", "origin": "original",
                  "problem": "p", "why": "w", "built": ["b"], "known_limits": ["k"]},
            "b": {"repo": "rb", "tier": "table", "order": 7, "group": "apps",
                  "problem": "p", "why": "w", "built": ["b"], "known_limits": ["k"],
                  "promote": {"when_paths": ["x", "y"], "replaces": "a"}},
        }  # fmt: skip
        facts = {"repos": {"rb": {"paths": {"x": True, "y": True}}}}
        result, problems = promote.apply_promotions(projects, facts)
        self.assertEqual(problems, [])
        self.assertEqual((result["b"]["tier"], result["b"]["order"]), ("featured", 2))
        self.assertEqual((result["a"]["tier"], result["a"]["group"]), ("table", "apps"))
        self.assertEqual((projects["a"]["tier"], projects["b"]["tier"]), ("featured", "table"))
        facts["repos"]["rb"]["paths"]["y"] = False
        unchanged, _ = promote.apply_promotions(projects, facts)
        self.assertEqual((unchanged["a"]["tier"], unchanged["b"]["tier"]), ("featured", "table"))
        self.assertEqual(promote.apply_promotions(projects, {})[0]["b"]["tier"], "table")

    def test_promotion_that_cannot_apply_is_reported(self):
        projects = {
            "a": {"repo": "ra", "tier": "table", "order": 1, "group": "apps"},
            "b": {"repo": "rb", "tier": "table", "order": 2, "group": "apps",
                  "promote": {"when_paths": ["x"], "replaces": "a"}},
        }  # fmt: skip
        facts = {"repos": {"rb": {"paths": {"x": True}}}}
        result, problems = promote.apply_promotions(projects, facts)
        self.assertEqual({p.rule for p in problems}, {"PROMOTE"})
        self.assertEqual(result["b"]["tier"], "table")


class ChecksumTest(SiteCase):
    def test_sha256sums_lists_every_file_except_itself_with_correct_hashes(self):
        self.build_ok()
        lines = self.read("SHA256SUMS").splitlines()
        self.assertEqual(self.read("SHA256SUMS")[-1], "\n")
        entries = [line.split("  ", 1) for line in lines]
        paths = [path for _, path in entries]
        self.assertEqual(paths, sorted(paths))
        files = {p.relative_to(self.dist).as_posix() for p in self.dist.rglob("*") if p.is_file()}
        self.assertEqual(set(paths), files - {"SHA256SUMS"})
        for digest, path in entries:
            actual = hashlib.sha256((self.dist / path).read_bytes()).hexdigest()
            self.assertEqual(digest, actual, path)


class SecurityTxtTest(SiteCase):
    CONTACT = "https://github.com/trooperthorn/trooperthorn.github.io/security/advisories/new"
    WELL_KNOWN = ".well-known/security.txt"

    def set_flag(self, value: str) -> None:
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(
            text + "\n[security]\nprivate_reporting = " + value + "\n",
            encoding="utf-8",
            newline="\n",
        )

    def enable(self) -> None:
        self.set_flag("true")

    def test_no_security_txt_without_flag(self):
        self.build_ok()
        self.assertFalse((self.dist / self.WELL_KNOWN).exists())
        self.assertNotIn('id="disclosure"', self.read("security.html"))
        self.assertNotIn("security.txt", self.read("SHA256SUMS"))

    def test_flag_false_emits_nothing(self):
        self.set_flag("false")
        self.build_ok()
        self.assertFalse((self.dist / self.WELL_KNOWN).exists())
        self.assertNotIn('id="disclosure"', self.read("security.html"))

    def test_security_txt_written_with_flag(self):
        self.enable()
        self.build_ok()
        self.assertEqual(
            self.read(self.WELL_KNOWN).split("\n"),
            [
                "Contact: " + self.CONTACT,
                "Expires: 2027-06-04T18:00:00Z",
                "Preferred-Languages: en",
                "Canonical: https://trooperthorn.github.io/.well-known/security.txt",
                "Policy: https://trooperthorn.github.io/security.html#disclosure",
                "",
            ],
        )

    def test_security_txt_expires_derived_from_collected_at(self):
        self.enable()
        facts = self.load_facts()
        facts["collected_at"] = "2026-01-01T00:00:00Z"
        self.save_facts(facts)
        self.build_ok()
        self.assertIn("\nExpires: 2026-06-30T00:00:00Z\n", self.read(self.WELL_KNOWN))

    def test_security_txt_is_ascii_lf(self):
        self.enable()
        self.build_ok()
        data = (self.dist / self.WELL_KNOWN).read_bytes()
        data.decode("ascii")
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.endswith(b"\n"))

    def test_security_txt_in_sha256sums(self):
        self.enable()
        self.build_ok()
        digest = hashlib.sha256((self.dist / self.WELL_KNOWN).read_bytes()).hexdigest()
        self.assertIn(f"{digest}  {self.WELL_KNOWN}\n", self.read("SHA256SUMS"))
        # The verify recipe refuses paths matching this pattern; the dot-directory must pass.
        unsafe = re.compile(r"^/|\\|:|(^|/)\.\.(/|$)")
        self.assertIsNone(unsafe.search(self.WELL_KNOWN))

    def test_disclosure_section_with_flag(self):
        self.enable()
        self.build_ok()
        page = self.read("security.html")
        self.assertIn('<section id="disclosure" aria-labelledby="disclosure-h">', page)
        self.assertIn(
            '<h2 id="disclosure-h">You can report a security problem privately</h2>', page
        )
        self.assertIn(
            "<p>If you find a security problem in this site, please report it through GitHub "
            "private vulnerability reporting on the site's repository rather than in a public "
            "issue. The same address is published in this site's security.txt file.</p>",
            html.unescape(page),
        )
        self.assertIn(f'<a href="{self.CONTACT}">Report a vulnerability privately</a>', page)
        self.assertIn('<a href="/.well-known/security.txt">security.txt</a>', page)

    def test_security_txt_has_no_mailto_or_encryption(self):
        self.enable()
        self.build_ok()
        text = self.read(self.WELL_KNOWN)
        self.assertNotIn("mailto:", text)
        self.assertNotIn("Encryption", text)
        self.assertNotIn("@", text)

    def test_built_output_passes_post_gates_with_flag(self):
        self.enable()
        self.build_ok()
        self.assertEqual(check.run_post(self.root, strict=True), [])


class LinkTest(SiteCase):
    def test_all_internal_links_are_root_absolute(self):
        self.build_ok()
        for path in self.html_files():
            collector = LinkCollector()
            collector.feed(path.read_text(encoding="utf-8"))
            self.assertTrue(collector.links)
            for tag, value in collector.links:
                external = value.startswith(("https://", "mailto:"))
                local = value.startswith(("/", "#")) and not value.startswith("//")
                self.assertTrue(external or local, f"{path.name}: <{tag}> {value}")

    def test_decision_links_path_and_anchor_at_pinned_sha(self):
        self.build_ok()
        sha = self.load_facts()["repos"]["ha_int_demo"]["sha"]
        page = self.read("projects/demo-panel.html")
        url = f"https://github.com/trooperthorn/ha_int_demo/blob/{sha}/docs/decisions/001-serial.md#context"
        self.assertIn(f'href="{url}"', page)


class OutputFolderTest(SiteCase):
    def test_refuses_to_replace_a_folder_that_is_not_a_build(self):
        self.dist.mkdir()
        (self.dist / "keep.txt").write_text("mine", encoding="utf-8")
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(lines and lines[0].startswith("BUILD "), lines)
        self.assertEqual((self.dist / "keep.txt").read_text(encoding="utf-8"), "mine")

    def test_missing_facts_fails_with_a_schema_problem(self):
        (self.root / "data" / "facts.json").unlink()
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("SCHEMA data/facts.json"), lines)
        self.assertFalse(self.dist.exists())

    def test_bad_content_stops_before_writing(self):
        self.edit("content/site.toml", 'handle = "trooperthorn"', 'handle = ""')
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("SCHEMA "), lines)
        self.assertFalse(self.dist.exists())


class FooterContactTest(SiteCase):
    def footer(self) -> str:
        self.build_ok()
        index = self.read("index.html")
        return index[index.index('<footer class="site-footer">'):index.index("</footer>")]

    def test_contact_has_no_list_markup(self):
        self.build_ok()
        index = self.read("index.html")
        contact = index.split('<section id="contact"')[1].split("</section>")[0]
        self.assertNotIn("<ul", contact)
        self.assertNotIn("<li", contact)
        self.assertIn('<p class="actions">', contact)

    def test_contact_links_keep_rel_me(self):
        self.edit(
            "content/site.toml",
            "[contact]\n",
            '[contact]\ngithub = "https://github.com/trooperthorn/"\n',
        )
        self.build_ok()
        index = self.read("index.html")
        contact = index.split('<section id="contact"')[1].split("</section>")[0]
        self.assertEqual(contact.count('rel="me"'), 2)
        self.assertNotIn("itemprop", contact)

    def test_footer_links_verify_anchor_exists(self):
        footer = self.footer()
        self.assertIn('<a href="/method.html#verify">Verify this site</a>', footer)
        self.assertIn('<section id="verify"', self.read("method.html"))

    def test_footer_lists_sha256sums_and_attestations(self):
        footer = self.footer()
        site = self.load_site_person()
        base = f"https://github.com/{site['handle']}/{site['site_repo']}"
        self.assertIn('<a href="/SHA256SUMS">SHA256SUMS</a>', footer)
        self.assertIn(f'<a href="{base}/attestations">Attestations</a>', footer)
        self.assertIn(f'<a href="{base}">Site source</a>', footer)
        self.assertIn('<p class="colophon"><strong>', footer)
        self.assertEqual(footer.count('<ul class="meta">'), 1)

    def test_footer_date_from_facts(self):
        facts = self.load_facts()
        facts["collected_at"] = "2031-02-03T04:05:06Z"
        self.save_facts(facts)
        line = "<li>Facts collected 2031-02-03 from public default branches</li>"
        self.assertIn(line, self.footer())

    def load_site_person(self) -> dict:
        import tomllib

        text = (self.root / "content" / "site.toml").read_text(encoding="utf-8")
        return tomllib.loads(text)["person"]


class SecurityWeightTest(SiteCase):
    WRITING = 'contact = "You can reach me by email"\n'
    WRITING_KEY = WRITING + 'writing = "I publish threat models and reference guides"\n'

    def test_evidence_link_text_unique_on_index(self):
        panel = "content/projects/demo-panel.toml"
        self.edit(
            panel,
            'id = "log-redaction"\ncontrol = "audit"\nstatus = "intent"',
            'id = "log-redaction"\ncontrol = "audit"\nstatus = "enforced"\nrank = 2',
        )
        self.edit(
            panel,
            'text = "Logs are meant to omit secrets."\nscope = "No test asserts this yet."\n',
            'text = "Logs omit secrets."\n\n[claim.code]\npath = "custom_components/demo/ws.py"\n'
            'anchor = "def require_owner("\n\n[claim.test]\npath = "tests/test_ws.py"\n'
            'name = "test_non_owner_refused"\n',
        )
        self.build_ok()
        index = self.read("index.html")
        texts = re.findall(r'<a href="/security\.html#[^"]*">(Evidence for [^<]*)</a>', index)
        self.assertEqual(len(texts), 2)
        self.assertEqual(len(set(texts)), 2)
        self.assertIn("Evidence for Demo Panel: Access control", texts)
        self.assertIn("Evidence for Demo Panel: Audit and logging", texts)

    def test_matrix_repo_links_announce_destination(self):
        self.build_ok()
        rows = re.findall(r'<th scope="row">(.*?)</th>', self.read("security.html"))
        self.assertTrue(rows)
        for cell in rows:
            self.assertIn('<span class="visually-hidden"> repository on GitHub</span></a>', cell)

    def writing_section(self) -> str:
        return self.read("index.html").split('<section id="writing"')[1].split("</section>")[0]

    def test_writing_lists_the_documents_marked_record(self):
        self.edit("content/site.toml", self.WRITING, self.WRITING_KEY)
        self.edit("content/projects/demo-panel.toml", 'path = "docs/security.md"\n',
                  'path = "docs/security.md"\nrecord = true\n')
        self.build_ok()
        section = self.writing_section()
        hrefs = re.findall(r'href="([^"]+)"', section)
        self.assertEqual(len(hrefs), 2)
        self.assertRegex(hrefs[0], r"^https://github\.com/trooperthorn/ha_int_demo/blob/[0-9a-f]+/")
        self.assertTrue(hrefs[0].endswith("docs/security.md"))
        self.assertEqual(hrefs[1], "/security.html#threat-models")

    def test_writing_section_absent_without_records(self):
        self.edit("content/site.toml", self.WRITING, self.WRITING_KEY)
        self.build_ok()
        self.assertNotIn('id="writing"', self.read("index.html"))

    def test_writing_list_absent_without_heading(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertNotIn('id="writing"', index)
        self.assertNotIn("Threat models on the security page", index)

    def test_real_writing_content_matches_the_approved_wording(self):
        with (REPO / "content" / "site.toml").open("rb") as handle:
            site = tomllib.load(handle)
        self.assertEqual(
            site["headings"]["writing"],
            "I keep threat models, control mappings and decisions in the open",
        )


class CoverSheetTest(SiteCase):
    """The leadership, risk and private tables of site.toml, and what they render."""

    TABLES = """
[[leadership]]
area = "Program ownership"
text = "I owned a program."

[[risk]]
risk = "A viewer could write."
decision = "reduce"
treatment = "The server refuses it."
remains = "Owners still can."
project = "demo-panel"
claim = "ws-gating"

[[risk]]
risk = "One panel only."
decision = "accept"
treatment = "I accepted it."
remains = "A second panel needs a second instance."
project = "demo-panel"

[[private]]
slug = "quiet-tool"
title = "Quiet Tool"
description = "A private tool, described only."
summary = "It answers questions offline."
purpose = "It keeps names right."
features = ["Lookup: it finds a name.", "Check: it refuses a wrong one."]
"""

    def add_tables(self) -> None:
        path = self.root / "content" / "site.toml"
        path.write_text(path.read_text("utf-8") + self.TABLES, encoding="utf-8", newline="\n")

    def test_risk_rows_link_a_claim_or_the_known_limits(self):
        self.add_tables()
        self.build_ok()
        section = self.read("index.html").split('<section id="approach"')[1].split("</section>")[0]
        self.assertIn('<strong class="decision">Reduced</strong> The server refuses it.', section)
        self.assertIn('<strong class="decision">Accepted</strong>', section)
        self.assertEqual(
            re.findall(r'href="([^"]+)"', section),
            ["/security.html#claim-demo-panel-ws-gating", "/projects/demo-panel.html#limits"],
        )
        self.assertIn('id="claim-demo-panel-ws-gating"', self.read("security.html"))
        self.assertIn('id="limits"', self.read("projects/demo-panel.html"))

    def test_risk_link_rule_names_the_broken_row(self):
        self.add_tables()
        for old, new, message in (
            ('claim = "ws-gating"', 'claim = "gone"', "risk[0] names claim 'gone'"),
            ('project = "demo-panel"\nclaim', 'project = "gone"\nclaim', "names project 'gone'"),
        ):
            with self.subTest(new=new):
                self.edit("content/site.toml", old, new)
                site = tomllib.loads((self.root / "content" / "site.toml").read_text("utf-8"))
                demo = self.root / "content" / "projects" / "demo-panel.toml"
                projects = {"demo-panel": tomllib.loads(demo.read_text("utf-8"))}
                found = prerules.check_risk_links(site, projects)
                self.assertEqual([p.rule for p in found], ["RISK-LINK"])
                self.assertIn(message, found[0].message)
                self.edit("content/site.toml", new, old)

    def test_private_project_is_described_without_links_or_status(self):
        self.add_tables()
        self.build_ok()
        page = self.read("projects/quiet-tool.html")
        main = page.split("<main", 1)[1].split("</main>", 1)[0]
        self.assertIn("This repository is private", main)
        self.assertIn("<li>Lookup: it finds a name.</li>", main)
        self.assertEqual(re.findall(r'href="([^"]+)"', main), ["/#work"])
        self.assertNotIn("status-", main)
        self.assertIn("/projects/quiet-tool.html</loc>", self.read("sitemap.xml"))
        for name in ("index.html", "projects/index.html"):
            self.assertIn('<a href="/projects/quiet-tool.html">Quiet Tool</a>', self.read(name))
        self.assertNotIn("quiet-tool", self.read("security.html"))

    def test_private_slug_may_not_shadow_a_project(self):
        self.add_tables()
        self.edit("content/site.toml", 'slug = "quiet-tool"', 'slug = "demo-panel"')
        code, lines = run_build(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(any("demo-panel" in line for line in lines), lines)

    def test_nav_links_risk_only_when_the_section_exists(self):
        self.add_tables()
        self.build_ok()
        header = self.read("index.html").split("</header>")[0]
        self.assertIn('<li><a href="/#approach">Risk</a></li>', header)

    def test_cover_leadership_line_is_marked_self_reported(self):
        self.edit("content/site.toml", "[copy]\n", '[copy]\nleadership = "I owned a budget."\n')
        self.build_ok()
        cover = self.read("index.html").split('class="cover-said"')[1].split("</div>")[0]
        line = re.search(r'<p class="career-line">I owned a budget\. (.*?)</p>', cover)
        self.assertIsNotNone(line)
        self.assertIn('href="/#self-reported"', line.group(1))

    def test_brief_is_shown_at_home_and_the_full_text_in_the_register(self):
        self.edit("content/projects/demo-panel.toml", "rank = 1\n",
                  'rank = 1\nbrief = "Only owners write."\n')  # fmt: skip
        self.build_ok()
        index, security = self.read("index.html"), self.read("security.html")
        self.assertIn("Only owners write.", index)
        self.assertNotIn("Write commands refuse non-owners", index)
        self.assertIn("Write commands refuse non-owners", security)
        self.assertNotIn("Only owners write.", security)

    def test_leadership_rows_render_in_experience(self):
        self.add_tables()
        self.build_ok()
        about = self.read("index.html").split('<section id="about"')[1].split("</section>")[0]
        self.assertIn("<dt>Program ownership</dt><dd>I owned a program.</dd>", about)

    def test_sections_absent_without_their_tables(self):
        self.build_ok()
        index = self.read("index.html")
        self.assertNotIn('id="approach"', index)
        self.assertNotIn('class="leadership', index)
        self.assertNotIn('id="private"', self.read("projects/index.html"))


if __name__ == "__main__":
    unittest.main()

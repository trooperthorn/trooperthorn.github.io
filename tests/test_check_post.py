"""Post-build gate tests: the good tree passes, and each mutation fails exactly one rule."""

import contextlib
import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import check
from sitelib import htmlrules, postrules

REPO = Path(__file__).resolve().parent.parent
GOOD = Path(__file__).resolve().parent / "fixtures" / "check_post" / "good"
EM_DASH = "\u2014"
INDEX = "dist/index.html"
CSP_LINE = (
    '<meta http-equiv="Content-Security-Policy" content="' + htmlrules.CSP_VALUE + '">\n'
)
REFERRER_LINE = '<meta name="referrer" content="no-referrer">\n'
BODY_START = "<body>\n"


def run(root: Path, *flags: str) -> tuple[int, list[str]]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = check.main(["--post", "--root", str(root), *flags])
    return code, out.getvalue().splitlines()


class PostCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        shutil.copytree(GOOD, self.root)

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")

    def add_body(self, markup: str, rel: str = INDEX) -> None:
        self.edit(rel, BODY_START, BODY_START + markup + "\n")

    def assert_only(self, rule: str, *flags: str) -> list[str]:
        code, lines = run(self.root, *flags)
        self.assertEqual(code, 1, lines)
        self.assertTrue(lines)
        for line in lines:
            self.assertTrue(line.startswith(rule + " "), lines)
        return lines


class GoodTreeTest(PostCase):
    def test_good_tree_passes_plain_and_strict(self):
        self.assertEqual(run(self.root), (0, []))
        self.assertEqual(run(self.root, "--strict"), (0, []))

    def test_missing_dist_is_reported(self):
        shutil.rmtree(self.root / "dist")
        code, lines = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 1)

    def test_binary_files_are_not_scanned(self):
        data = b"\x89PNG\x00\x00" + EM_DASH.encode("utf-8") + b" 10.0.0.1"
        (self.root / "dist" / "static" / "pic.png").write_bytes(data)
        self.assertEqual(run(self.root), (0, []))


class SitemapTest(PostCase):
    SITEMAP = "dist/sitemap.xml"
    ROOT_LOC = "  <url><loc>https://example.org/</loc></url>\n"

    def test_sitemap_rule_flags_missing_page(self):
        self.edit(
            self.SITEMAP, "  <url><loc>https://example.org/projects/demo.html</loc></url>\n", ""
        )
        lines = self.assert_only("SITEMAP")
        self.assertEqual(len(lines), 1)
        self.assertIn("/projects/demo.html is not listed", lines[0])

    def test_sitemap_rule_flags_duplicate_loc(self):
        self.edit(self.SITEMAP, self.ROOT_LOC, self.ROOT_LOC * 2)
        lines = self.assert_only("SITEMAP")
        self.assertEqual(len(lines), 1)
        self.assertIn("listed more than once", lines[0])

    def test_sitemap_rule_flags_missing_robots_reference(self):
        self.edit("dist/robots.txt", "Sitemap: https://example.org/sitemap.xml\n", "")
        lines = self.assert_only("SITEMAP")
        self.assertEqual(len(lines), 1)
        self.assertIn("robots.txt", lines[0])

    def test_sitemap_rule_flags_listed_404(self):
        listed = self.ROOT_LOC.replace("/</loc>", "/404.html</loc>")
        self.edit(self.SITEMAP, self.ROOT_LOC, self.ROOT_LOC + listed)
        lines = self.assert_only("SITEMAP")
        self.assertIn("/404.html has no page", lines[0])

    def test_sitemap_rule_flags_missing_files(self):
        (self.root / "dist" / "robots.txt").unlink()
        (self.root / "dist" / "sitemap.xml").unlink()
        lines = self.assert_only("SITEMAP")
        self.assertEqual(len(lines), 2)


class TextRuleTest(PostCase):
    def test_em_dash_character(self):
        self.add_body("<p>one " + EM_DASH + " two</p>")
        lines = self.assert_only("EMDASH")
        self.assertIn(INDEX, lines[0])

    def test_named_entity(self):
        self.add_body("<p>one &md" + "ash; two</p>")
        self.assert_only("EMDASH")

    def test_numeric_entities(self):
        self.add_body("<p>&#8212; &#x2014; &#X2014;</p>")
        self.assertEqual(len(self.assert_only("EMDASH")), 3)

    def test_em_dash_in_css_is_found(self):
        self.edit("dist/static/site.css", "body", "/* " + EM_DASH + " */ body")
        self.assert_only("EMDASH")

    def test_model_name(self):
        self.add_body("<p>Written with " + "Clau" + "de.</p>")
        self.assert_only("ATTRIBUTION")

    def test_vendor_name_any_case(self):
        self.add_body("<p>" + "OPEN" + "AI and " + "gp" + "t-4</p>")
        self.assertEqual(len(self.assert_only("ATTRIBUTION")), 2)

    def test_generator_meta_tag(self):
        self.edit(INDEX, REFERRER_LINE, REFERRER_LINE + '<meta name="generator" content="x">\n')
        self.assert_only("ATTRIBUTION")

    def test_trailer(self):
        self.add_body("<p>Co-Authored-" + "By: Someone</p>")
        self.assert_only("ATTRIBUTION")

    def test_ofl_text_is_exempt_but_other_text_is_not(self):
        rel = "dist/static/fonts/OFL.txt"
        ofl = self.root / rel
        ofl.parent.mkdir(parents=True, exist_ok=True)
        ofl.write_text(f"Licence {EM_DASH} text 10.1.2.3\n", encoding="utf-8", newline="\n")
        self.assertEqual(run(self.root), (0, []))
        self.assertEqual(postrules.unreadable_text(self.root, "dist"), [])
        ofl.write_bytes(b"\xff\xfe bad")
        self.assertEqual(postrules.unreadable_text(self.root, "dist"), [])
        ofl.unlink()
        other = self.root / "dist" / "static" / "fonts" / "OTHER.txt"
        other.write_text(f"Licence {EM_DASH} text 10.1.2.3\n", encoding="utf-8", newline="\n")
        code, lines = run(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith("EMDASH ") for line in lines), lines)
        self.assertTrue(any(line.startswith("PRIVATE-ADDR ") for line in lines), lines)

    def test_private_address_in_html_is_still_found_beside_exempt_file(self):
        ofl = self.root / "dist" / "static" / "fonts" / "OFL.txt"
        ofl.parent.mkdir(parents=True, exist_ok=True)
        ofl.write_text("10.1.2.3\n", encoding="utf-8", newline="\n")
        self.add_body("<p>Host 10.1.2.3 here</p>")
        self.assert_only("PRIVATE-ADDR")

    def test_private_ten_address(self):
        self.add_body("<p>Host 10.1.2.3 here</p>")
        self.assert_only("PRIVATE-ADDR")

    def test_each_private_range_is_found(self):
        samples = [
            "172.16.5.5", "172.31.255.1", "192.168.1.20", "100.64.0.9", "100.127.1.1",
            "169.254.10.10", "127.0.0.1", "fd12:3456:789a::1", "fe80::1", "::1",
        ]  # fmt: skip
        self.add_body("".join(f"<p>{s}</p>" for s in samples))
        self.assertEqual(len(self.assert_only("PRIVATE-ADDR")), len(samples))

    def test_public_addresses_and_versions_pass(self):
        self.add_body("<p>8.8.8.8 172.32.0.1 100.128.0.1 192.169.0.1 v1.2.3.4 2001:db8::1</p>")
        self.assertEqual(run(self.root), (0, []))

    def test_lan_host_name(self):
        self.add_body("<p>Open panel.lan to see it.</p>")
        self.assert_only("PRIVATE-ADDR")

    def test_other_internal_suffixes_and_localhost(self):
        names = ["nas.local", "api.internal", "pi.home.arpa", "box.home", "localhost"]
        self.add_body("".join(f"<p>{n}</p>" for n in names))
        self.assertEqual(len(self.assert_only("PRIVATE-ADDR")), len(names))

    def test_private_address_in_content_is_found(self):
        self.edit("content/site.toml", "Fixture Site", "Fixture 192.168.0.5")
        lines = self.assert_only("PRIVATE-ADDR")
        self.assertIn("content/site.toml", lines[0])

    def test_sentinel_only_fails_with_strict(self):
        self.edit("content/site.toml", "https://example.org/in/fixture", "__SET_ME__")
        self.assertEqual(run(self.root), (0, []))
        lines = self.assert_only("SENTINEL", "--strict")
        self.assertIn("content/site.toml", lines[0])

    def test_sentinel_in_dist_with_strict(self):
        self.add_body("<p>__SET_ME__</p>")
        self.assertEqual(run(self.root), (0, []))
        self.assert_only("SENTINEL", "--strict")


class CspTest(PostCase):
    def test_missing_csp(self):
        self.edit(INDEX, CSP_LINE, "")
        self.assert_only("CSP")

    def test_referrer_before_csp(self):
        self.edit(INDEX, CSP_LINE + REFERRER_LINE, REFERRER_LINE + CSP_LINE)
        self.assertEqual(len(self.assert_only("CSP")), 2)

    def test_charset_not_first(self):
        charset = '<meta charset="utf-8">\n'
        self.edit(INDEX, charset + CSP_LINE, CSP_LINE + charset)
        self.assert_only("CSP")

    def test_wrong_policy_value(self):
        self.edit(INDEX, "default-src 'none'", "default-src 'self'")
        self.assert_only("CSP")

    def test_wrong_referrer_value(self):
        self.edit(INDEX, 'content="no-referrer"', 'content="origin"')
        self.assert_only("CSP")

    def test_page_without_head(self):
        self.edit("dist/404.html", "<head>", "<!-- none -->")
        self.assertTrue(any("head" in line for line in self.assert_only("CSP")))


class NoScriptTest(PostCase):
    def test_script_tag(self):
        self.add_body("<script>var a = 1;</script>")
        self.assert_only("NO-SCRIPT")

    def test_script_src(self):
        (self.root / "dist" / "static" / "a.js").write_text("", encoding="utf-8", newline="\n")
        self.add_body('<script src="/static/a.js"></script>')
        self.assert_only("NO-SCRIPT")

    def test_same_origin_font_preload_passes_no_script(self):
        font = self.root / "dist" / "static" / "fonts" / "a.woff2"
        font.parent.mkdir(parents=True)
        font.write_bytes(b"wOF2")
        link = (
            '<link rel="preload" href="/static/fonts/a.woff2" as="font" type="font/woff2"'
            " crossorigin>\n"
        )
        sheet = '<link rel="stylesheet" href="/static/site.css">\n'
        self.edit(INDEX, sheet, sheet + link)
        self.assertEqual(run(self.root, "--strict"), (0, []))

    def test_style_attribute(self):
        self.add_body('<p style="color: red">x</p>')
        self.assert_only("NO-SCRIPT")

    def test_onclick_attribute(self):
        self.add_body('<p onclick="go()">x</p>')
        self.assert_only("NO-SCRIPT")

    def test_cross_origin_stylesheet(self):
        self.edit(INDEX, 'href="/static/site.css"', 'href="https://cdn.example.org/site.css"')
        self.assert_only("NO-SCRIPT")

    def test_protocol_relative_stylesheet(self):
        self.edit(INDEX, 'href="/static/site.css"', 'href="//cdn.example.org/site.css"')
        self.assert_only("NO-SCRIPT")

    def test_cross_origin_image(self):
        self.add_body('<img src="https://example.org/a.png" alt="">')
        self.assert_only("NO-SCRIPT")

    def test_external_anchor_is_allowed(self):
        self.add_body('<a href="https://example.org/x">x</a><a href="http://example.org">y</a>')
        self.assertEqual(run(self.root), (0, []))


class LinkTest(PostCase):
    def test_broken_root_absolute_link(self):
        self.add_body('<a href="/missing.html">x</a>')
        lines = self.assert_only("INTERNAL-LINK")
        self.assertIn("/missing.html", lines[0])

    def test_broken_relative_link_from_nested_page(self):
        self.add_body('<a href="gone.html">x</a>', "dist/projects/demo.html")
        self.assert_only("INTERNAL-LINK")

    def test_relative_link_resolves_against_the_page_folder(self):
        self.add_body('<a href="demo.html">x</a>', "dist/projects/demo.html")
        self.assertEqual(run(self.root), (0, []))

    def test_directory_needs_index_html(self):
        (self.root / "dist" / "empty").mkdir()
        self.add_body('<a href="/empty/">x</a>')
        self.assert_only("INTERNAL-LINK")

    def test_broken_src_and_fragment_of_missing_page(self):
        self.add_body('<img src="/static/none.svg" alt=""><a href="/nope.html#top">x</a>')
        self.assertEqual(len(self.assert_only("INTERNAL-LINK")), 2)

    def test_link_escaping_dist_fails(self):
        self.add_body('<a href="../../index.html">x</a>', "dist/projects/demo.html")
        self.assert_only("INTERNAL-LINK")

    def test_query_string_is_ignored(self):
        self.add_body('<a href="/projects/demo.html?x=1">x</a>')
        self.assertEqual(run(self.root), (0, []))


class BasicsTest(PostCase):
    def test_two_h1(self):
        self.add_body("<h1>Again</h1>")
        self.assert_only("HTML-BASICS")

    def test_no_h1(self):
        self.edit(INDEX, "<h1>Fixture Site</h1>", "<h2>Fixture Site</h2>")
        self.assert_only("HTML-BASICS")

    def test_wrong_lang(self):
        self.edit(INDEX, '<html lang="en">', '<html lang="fr">')
        self.assert_only("HTML-BASICS")

    def test_missing_title(self):
        self.edit(INDEX, "<title>Home</title>", "")
        self.assert_only("HTML-BASICS")

    def test_missing_description(self):
        tag = '<meta name="description" content="Fixture page for the post-build rules.">\n'
        self.edit(INDEX, tag, "")
        self.assert_only("HTML-BASICS")


class RobustnessTest(PostCase):
    def test_wrong_case_link_fails(self):
        self.add_body('<a href="/Projects/Demo.html">x</a>')
        self.assert_only("INTERNAL-LINK")

    def test_backslash_and_drive_links_fail(self):
        self.add_body(r'<a href="..\..\x">x</a><a href="a/C:/x">y</a>')
        self.assert_only("INTERNAL-LINK")

    def test_non_utf8_html_is_reported(self):
        (self.root / "dist" / "latin.html").write_bytes("caf\xe9".encode("latin-1"))
        loc = "  <url><loc>https://example.org/latin.html</loc></url>\n"
        self.edit("dist/sitemap.xml", "</urlset>", loc + "</urlset>")
        self.assert_only("ENCODING")

    def test_private_address_is_not_echoed(self):
        self.add_body("<p>10.1.2.3</p>")
        _, lines = run(self.root)
        self.assertFalse(any("10.1.2.3" in line for line in lines))

    def test_generated_by_prose_passes(self):
        self.add_body("<p>Reports generated by the integration.</p>")
        self.assertEqual(run(self.root), (0, []))


class SecurityTxtTest(PostCase):
    FILE = "dist/.well-known/security.txt"
    EXPIRES = "Expires: 2027-06-04T18:00:00Z"

    def test_good_tree_has_the_file_and_passes(self):
        self.assertTrue((self.root / self.FILE).is_file())
        self.assertEqual(run(self.root, "--strict"), (0, []))

    def test_no_file_and_no_disclosure_passes(self):
        (self.root / self.FILE).unlink()
        self.edit("dist/security.html", 'id="disclosure"', 'id="other"')
        self.assertEqual(run(self.root), (0, []))

    def test_security_txt_missing_when_disclosure_present_fails(self):
        (self.root / self.FILE).unlink()
        lines = self.assert_only("SECURITY-TXT")
        self.assertEqual(len(lines), 1)
        self.assertIn("disclosure", lines[0])

    def test_security_txt_expires_before_collected_fails(self):
        self.edit(self.FILE, self.EXPIRES, "Expires: 2026-12-06T17:59:59Z")
        lines = self.assert_only("SECURITY-TXT")
        self.assertEqual(len(lines), 1)
        self.assertIn("not later than collected_at", lines[0])

    def test_security_txt_expires_over_a_year_fails(self):
        self.edit(self.FILE, self.EXPIRES, "Expires: 2027-12-07T18:00:00Z")
        lines = self.assert_only("SECURITY-TXT")
        self.assertEqual(len(lines), 1)
        self.assertIn("365", lines[0])

    def test_security_txt_expires_at_exactly_a_year_passes(self):
        self.edit(self.FILE, self.EXPIRES, "Expires: 2027-12-06T18:00:00Z")
        self.assertEqual(run(self.root), (0, []))

    def test_security_txt_unparseable_expires_fails(self):
        self.edit(self.FILE, self.EXPIRES, "Expires: next year")
        self.assertEqual(len(self.assert_only("SECURITY-TXT")), 1)

    def test_security_txt_repeated_expires_fails(self):
        self.edit(self.FILE, self.EXPIRES, self.EXPIRES + "\n" + self.EXPIRES)
        self.assertEqual(len(self.assert_only("SECURITY-TXT")), 1)

    def test_security_txt_wrong_canonical_fails(self):
        self.edit(self.FILE, "Canonical: https://example.org/", "Canonical: https://other.example/")
        lines = self.assert_only("SECURITY-TXT")
        self.assertEqual(len(lines), 1)
        self.assertIn("Canonical", lines[0])

    def test_security_txt_non_ascii_fails(self):
        self.edit(self.FILE, "Preferred-Languages: en", "Preferred-Languages: en, é")
        lines = self.assert_only("SECURITY-TXT")
        self.assertEqual(len(lines), 1)
        self.assertIn("ASCII", lines[0])

    def test_security_txt_no_contact_fails(self):
        self.edit(self.FILE, "Contact: https://example.org/report\n", "")
        lines = self.assert_only("SECURITY-TXT")
        self.assertEqual(len(lines), 1)
        self.assertIn("Contact", lines[0])

    def test_security_txt_policy_id_must_exist(self):
        self.edit(self.FILE, "security.html#disclosure", "security.html#nothing")
        self.assertEqual(len(self.assert_only("SECURITY-TXT")), 1)

    def test_security_txt_policy_file_must_exist(self):
        self.edit(self.FILE, "security.html#disclosure", "missing.html#disclosure")
        self.assertEqual(len(self.assert_only("SECURITY-TXT")), 1)

    def test_security_txt_without_policy_fails(self):
        self.edit(self.FILE, "Policy: https://example.org/security.html#disclosure\n", "")
        self.assertEqual(len(self.assert_only("SECURITY-TXT")), 1)


class SourceHygieneTest(unittest.TestCase):
    def test_sources_hold_no_literal_em_dash_or_model_name(self):
        names = re.compile("|".join(postrules._NAMES), re.IGNORECASE)
        files = sorted((REPO / "tools").rglob("*.py")) + sorted((REPO / "tests").glob("*.py"))
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(EM_DASH, text, path.name)
            self.assertNotIn("&" + "mdash;", text, path.name)
            self.assertIsNone(names.search(text), path.name)

    def test_postrules_pattern_matches_what_the_test_builds(self):
        self.assertTrue(postrules.check_attribution([("x", "Anthro" + "pic")]))

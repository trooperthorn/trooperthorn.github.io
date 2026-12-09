"""Token finder, resolver and prose markup tests."""

import re
import unittest

from sitelib.markup import format_number, link_allowed, render_prose
from sitelib.tokens import find_tokens, make_resolver, resolve_token

FACTS = {
    "repos": {
        "ha_int_demo": {
            "tests": {"functions": 1389, "method": "python-ast"},
            "probes": {"ws_owner": 46},
            "flag": True,
        }
    },
    "aggregates": {"shown_repos": 12},
}
TAGS = re.compile(r"</?(?:em|code|a|span)(?: [a-z]+=\"[^\"<>]*\")*>")


def render(text: str):
    return render_prose(text, make_resolver(FACTS), "f.toml")


class TokenTest(unittest.TestCase):
    def test_find_in_order(self):
        text = "a {n:agg.shown_repos} b {n:ha_int_demo.tests.functions} {x} {n:}"
        found = find_tokens(text)
        paths = [t.path for t in found]
        self.assertEqual(paths, ["agg.shown_repos", "ha_int_demo.tests.functions"])
        self.assertEqual(text[found[0].start : found[0].end], found[0].raw)

    def test_resolve_repo_and_agg(self):
        self.assertEqual(resolve_token("ha_int_demo.tests.functions", FACTS), 1389)
        self.assertEqual(resolve_token("ha_int_demo.probes.ws_owner", FACTS), 46)
        self.assertEqual(resolve_token("agg.shown_repos", FACTS), 12)

    def test_resolve_missing_or_non_numeric(self):
        for path in (
            "ha_int_demo.tests.nope",
            "nope.tests.functions",
            "ha_int_demo.tests.method",
            "ha_int_demo.tests",
            "ha_int_demo.flag",
            "agg.nope",
            "agg",
        ):
            self.assertIsNone(resolve_token(path, FACTS), path)
        self.assertIsNone(resolve_token("a.b", {}))


class MarkupTest(unittest.TestCase):
    def test_attestations_path_allowed(self):
        self.assertTrue(link_allowed("https://github.com/trooperthorn/trooperthorn.github.io/attestations"))
        self.assertFalse(link_allowed("https://github.com/someoneelse/repo/attestations"))

    def test_escapes_script_and_quotes(self):
        html, _ = render('<script>alert("x")</script> it\'s')
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&quot;x&quot;", html)
        self.assertIn("&#x27;", html)

    def test_no_raw_lt_from_input(self):
        html, _ = render("<b>x</b> *<i>y</i>* `<u>` [<s>](https://nvd.nist.gov/x)")
        self.assertNotIn("<", TAGS.sub("", html))

    def test_em_and_code(self):
        html, problems = render("an *odd* `a<b` case")
        self.assertEqual(html, "an <em>odd</em> <code>a&lt;b</code> case")
        self.assertEqual(problems, [])

    def test_code_is_not_expanded(self):
        html, _ = render("`*x* {n:agg.shown_repos}`")
        self.assertEqual(html, "<code>*x* {n:agg.shown_repos}</code>")

    def test_github_profile_with_trailing_slash_allowed(self):
        self.assertTrue(link_allowed("https://github.com/trooperthorn/"))

    def test_github_profile_without_slash_rejected(self):
        self.assertFalse(link_allowed("https://github.com/trooperthorn"))

    def test_github_dot_segments_refused(self):
        for url in (
            "https://github.com/trooperthorn/../evil/repo",
            "https://github.com/trooperthorn/%2e%2e/evil/repo",
        ):
            self.assertFalse(link_allowed(url), url)
            html, problems = render(f"[x]({url})")
            self.assertNotIn("<a", html)
            self.assertEqual([p.rule for p in problems], ["LINK"])

    def test_token_in_link_label(self):
        html, problems = render("[{n:agg.missing} repos](https://nvd.nist.gov/x)")
        self.assertEqual([p.rule for p in problems], ["TOKEN"])

    def test_allowlisted_links(self):
        for url in (
            "https://github.com/trooperthorn/ha_int_demo/blob/abc/x.py#L1-L2",
            "https://www.linkedin.com/in/example",
            "https://developers.home-assistant.io/docs/x",
            "https://nvd.nist.gov/vuln/detail/CVE-2024-1",
        ):
            html, problems = render(f"[go]({url})")
            self.assertEqual(html, f'<a href="{url}">go</a>')
            self.assertEqual(problems, [])

    def test_link_with_ampersand_is_escaped_once(self):
        html, problems = render("[q](https://nvd.nist.gov/x?a=1&b=2)")
        self.assertEqual(html, '<a href="https://nvd.nist.gov/x?a=1&amp;b=2">q</a>')
        self.assertEqual(problems, [])

    def test_refuses_other_host(self):
        html, problems = render("[go](https://example.com/x)")
        self.assertEqual(html, "go")
        self.assertEqual([p.rule for p in problems], ["LINK"])
        self.assertEqual(problems[0].file, "f.toml")

    def test_refuses_other_github_owner_and_tricks(self):
        for url in (
            "https://github.com/other/repo",
            "https://github.com.evil.example/trooperthorn/x",
            "https://user@github.com/trooperthorn/x",
            "http://github.com/trooperthorn/x",
            "https://github.com:8443/trooperthorn/x",
        ):
            self.assertFalse(link_allowed(url), url)

    def test_refuses_javascript_url(self):
        html, problems = render("[x](javascript:alert(1))")
        self.assertNotIn("href", html)
        self.assertEqual([p.rule for p in problems], ["LINK"])

    def test_malformed_bracketed_host_is_a_link_problem(self):
        for url in ("https://[a", "https://a]b/x", "https://[zz]/x", "https://[/a"):
            html, problems = render(f"see [x]({url}) now")
            self.assertNotIn("href", html, url)
            self.assertEqual([p.rule for p in problems], ["LINK"], url)
            self.assertFalse(link_allowed(url), url)

    def test_number_format(self):
        self.assertEqual(format_number(1389), "1,389")
        html, problems = render("There are {n:ha_int_demo.tests.functions} tests.")
        self.assertEqual(html, 'There are <span class="num">1,389</span> tests.')
        self.assertEqual(problems, [])

    def test_token_inside_em(self):
        html, _ = render("*{n:agg.shown_repos}*")
        self.assertEqual(html, '<em><span class="num">12</span></em>')

    def test_unresolved_token_is_reported_and_left_as_text(self):
        html, problems = render("{n:agg.missing}")
        self.assertEqual(html, "{n:agg.missing}")
        self.assertEqual([p.rule for p in problems], ["TOKEN"])


if __name__ == "__main__":
    unittest.main()

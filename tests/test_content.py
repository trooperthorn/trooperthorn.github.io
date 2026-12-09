"""Content schema tests: the valid fixture loads clean; each violation is one SCHEMA problem."""

import contextlib
import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import build
from sitelib import prerules
from sitelib.content import (
    FEATURED_HEADINGS,
    SITE_HEADING_KEYS,
    load_content,
    path_error,
    prose_fields,
)
from sitelib.problems import Problem, format_problem

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "site_basic"


class ContentCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        shutil.copytree(FIXTURE, self.root)

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")

    def assert_one_schema(self, filename: str):
        _, problems = load_content(self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertEqual(problems[0].rule, "SCHEMA")
        self.assertIn(filename, problems[0].file)


class ValidFixtureTest(ContentCase):
    def test_valid_fixture_has_no_problems(self):
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(data["projects"]), ["demo-fork", "demo-panel"])
        self.assertEqual(data["excluded"][0]["name"], "ha_int_scratch")

    def test_format_problem(self):
        line = format_problem(Problem("SCHEMA", "content/site.toml", "bad"))
        self.assertEqual(line, "SCHEMA content/site.toml: bad")


class SchemaViolationTest(ContentCase):
    P = "content/projects/demo-panel.toml"
    F = "content/projects/demo-fork.toml"

    def test_unknown_key(self):
        self.edit(self.P, "order = 1\n", 'order = 1\nbogus = "x"\n')
        self.assert_one_schema("demo-panel.toml")

    def test_unknown_key_in_site(self):
        self.edit("content/site.toml", 'handle = "trooperthorn"', 'handle = "t"\nextra = 1')
        self.assert_one_schema("site.toml")

    def test_bad_enum(self):
        self.edit(self.P, 'kind = "integration"', 'kind = "gadget"')
        self.assert_one_schema("demo-panel.toml")

    def test_bad_transport_kind(self):
        self.edit(self.P, 'kind = "serial"', 'kind = "carrier_pigeon"')
        self.assert_one_schema("demo-panel.toml")

    def test_wrong_type(self):
        self.edit(self.P, "order = 1", 'order = "first"')
        self.assert_one_schema("demo-panel.toml")

    def test_missing_featured_field(self):
        self.edit(self.P, 'why = "It shows serial and cloud edges in one diagram."\n', "")
        self.assert_one_schema("demo-panel.toml")

    def test_rework_without_upstream_ref(self):
        self.edit(self.F, 'origin = "fork"', 'origin = "rework"')
        self.assert_one_schema("demo-fork.toml")

    def test_table_without_group(self):
        self.edit(self.F, 'group = "forks"\n', "")
        self.assert_one_schema("demo-fork.toml")

    def test_absolute_path(self):
        self.edit(self.P, 'path = "docs/security.md"', 'path = "/etc/passwd"')
        self.assert_one_schema("demo-panel.toml")

    def test_drive_letter_path(self):
        self.edit(self.P, 'path = "docs/security.md"', 'path = "C:/docs/security.md"')
        self.assert_one_schema("demo-panel.toml")

    def test_dotdot_path(self):
        self.edit(self.P, 'path = "docs/security.md"', 'path = "docs/../../x.md"')
        self.assert_one_schema("demo-panel.toml")

    def test_backslash_path(self):
        self.edit(self.P, 'path = "docs/security.md"', 'path = "docs\\\\security.md"')
        self.assert_one_schema("demo-panel.toml")

    def test_bad_slug(self):
        shutil.copy(self.root / self.F, self.root / "content/projects/Bad_Slug.toml")
        self.assert_one_schema("Bad_Slug.toml")

    def test_project_slug_index_rejected(self):
        shutil.copy(self.root / self.F, self.root / "content/projects/index.toml")
        self.assert_one_schema("index.toml")
        _, problems = load_content(self.root)
        self.assertIn("reserved", problems[0].message)

    def test_bad_claim_status(self):
        self.edit(self.P, 'status = "enforced"', 'status = "mostly"')
        self.assert_one_schema("demo-panel.toml")

    def test_bad_exclusion_reason(self):
        self.edit("content/excluded.toml", 'reason = "scaffold"', 'reason = "boring"')
        self.assert_one_schema("excluded.toml")

    def test_unparseable_toml(self):
        (self.root / self.F).write_text("repo = [", encoding="utf-8")
        self.assert_one_schema("demo-fork.toml")

    def test_missing_site_file(self):
        (self.root / "content/site.toml").unlink()
        self.assert_one_schema("site.toml")

    def test_non_string_enum_values_do_not_raise(self):
        self.edit(self.P, 'kind = "integration"', 'kind = ["integration"]')
        self.assert_one_schema("demo-panel.toml")

    def test_inline_table_group_does_not_raise(self):
        self.edit(self.F, 'group = "forks"', "group = {a = 1}")
        self.assert_one_schema("demo-fork.toml")

    def test_directory_named_toml_is_reported(self):
        (self.root / "content/projects/odd.toml").mkdir()
        self.assert_one_schema("odd.toml")

    def test_missing_projects_folder_is_reported(self):
        shutil.rmtree(self.root / "content/projects")
        self.assert_one_schema("content/projects")

    def test_bad_repo_name(self):
        self.edit(self.F, 'repo = "ha_int_demo_fork"', 'repo = "../x"')
        self.assert_one_schema("demo-fork.toml")

    def test_independent_errors_all_reported(self):
        self.edit(self.P, "why = ", "whyx = ")
        self.edit(self.P, 'status = "', 'status = "bogus-')
        _, problems = load_content(self.root)
        self.assertGreaterEqual(len(problems), 3, problems)

    def test_misspelled_key_not_double_reported(self):
        self.edit(self.F, 'group = "forks"', 'group = "forks"\nupstream-ref = "x"')
        self.edit(self.F, 'origin = "fork"', 'origin = "rework"')
        self.assert_one_schema("demo-fork.toml")

    def test_path_error_helper(self):
        self.assertIsNone(path_error("docs/a.md"))
        self.assertIsNotNone(path_error(""))
        for bad in ("a/b\x00c", ".", "./a", "a/./b", "%2e%2e/x"):
            self.assertIsNotNone(path_error(bad), bad)


class HeadingsSchemaTest(ContentCase):
    P = "content/projects/demo-panel.toml"
    EVIDENCE = 'evidence = "Every count here is read from the repository"'

    def test_valid_headings_tables_load(self):
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertIn("problem", data["projects"]["demo-panel"]["headings"])
        self.assertIn("work", data["site"]["headings"])

    def test_unknown_project_key(self):
        self.edit(self.P, "[headings]\n", '[headings]\nsummary = "x"\n')
        self.assert_one_schema("demo-panel.toml")

    def test_unknown_site_key(self):
        self.edit("content/site.toml", "[headings]\n", '[headings]\nmethod = "x"\n')
        self.assert_one_schema("site.toml")

    def test_non_string_value(self):
        self.edit(self.P, self.EVIDENCE, "evidence = 5")
        self.assert_one_schema("demo-panel.toml")

    def test_link_in_heading(self):
        link = "[Docs](https://github.com/trooperthorn/ha_int_demo)"
        self.edit(self.P, self.EVIDENCE, f'evidence = "See {link}"')
        self.assert_one_schema("demo-panel.toml")

    def test_em_dash_in_heading(self):
        self.edit(self.P, self.EVIDENCE, 'evidence = "One \u2014 two"')
        self.assert_one_schema("demo-panel.toml")

    def test_bare_number_in_heading(self):
        self.edit(self.P, self.EVIDENCE, 'evidence = "All 1234 pass"')
        data, _ = load_content(self.root)
        problems = prerules.check_bare_numbers(data["site"], data["projects"])
        self.assertEqual([p.rule for p in problems], ["BARE-NUMBER"])

    def test_featured_project_missing_a_required_heading_is_a_schema_problem(self):
        for key in FEATURED_HEADINGS:
            with self.subTest(key=key):
                shutil.rmtree(self.root)
                shutil.copytree(FIXTURE, self.root)
                text = (self.root / self.P).read_text(encoding="utf-8")
                head, _, tail = text.partition("[headings]\n")
                lines = tail.splitlines(keepends=True)
                kept = [ln for ln in lines if not ln.startswith(f"{key} = ")]
                text = head + "[headings]\n" + "".join(kept)
                (self.root / self.P).write_text(text, encoding="utf-8", newline="\n")
                _, problems = load_content(self.root)
                self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
                self.assertIn(f"headings.{key}", problems[0].message)

    def test_decisions_heading_is_required_when_decisions_exist(self):
        self.edit(self.P, 'decisions = "I chose serial over a network path"\n', "")
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("headings.decisions", problems[0].message)

    def test_missing_headings_table_reports_every_required_heading(self):
        text = (self.root / self.P).read_text(encoding="utf-8")
        start, end = text.index("[headings]"), text.index("[[transports]]")
        self.edit(self.P, text[start:end], "")
        _, problems = load_content(self.root)
        self.assertEqual({p.rule for p in problems}, {"SCHEMA"})
        self.assertEqual(len(problems), len(FEATURED_HEADINGS) + 1)

    def test_site_missing_a_heading_is_a_schema_problem(self):
        self.edit("content/site.toml", 'contact = "You can reach me by email"\n', "")
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("headings.contact", problems[0].message)

    def test_contact_github_optional(self):
        _, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.edit(
            "content/site.toml",
            'in/example"' + chr(10),
            'in/example"' + chr(10) + 'github = "https://github.com/trooperthorn/"' + chr(10),
        )
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertEqual(data["site"]["contact"]["github"], "https://github.com/trooperthorn/")

    def test_contact_github_must_be_a_github_profile(self):
        for bad in (
            "https://www.linkedin.com/in/x/",
            "https://github.com/trooperthorn/some-repo/",
            "https://github.com/trooperthorn",
            "http://github.com/trooperthorn/",
        ):
            with self.subTest(bad=bad):
                self.setUp()
                self.edit(
                    "content/site.toml",
                    'in/example"' + chr(10),
                    'in/example"' + chr(10) + f'github = "{bad}"' + chr(10),
                )
                _, problems = load_content(self.root)
                self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
                self.assertIn("contact.github", problems[0].message)

    def test_plain_fields_reject_tokens_and_markup(self):
        for body in (
            'domains = ["{n:agg.shown_repos} repositories"]\n',
            'talks = ["`code`"]\n',
            'sectors = ["*Healthcare*"]\n',
        ):
            with self.subTest(body=body):
                self.setUp()
                self.add_expertise(body)
                _, problems = load_content(self.root)
                self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
                self.assertIn("plain text", problems[0].message)

    def add_verification(self, body: str) -> None:
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text + "\n[verification]\n" + body, encoding="utf-8", newline="\n")

    def test_verification_table_optional(self):
        _, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.add_verification('google = "abc_DEF-42"\nbing = "0123ABCD"\n')
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertEqual(data["site"]["verification"]["google"], "abc_DEF-42")

    def test_verification_rejects_unknown_key(self):
        self.add_verification('yandex = "abc"\n')
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("verification", problems[0].message)
        self.assertIn("yandex", problems[0].message)

    def test_verification_rejects_bad_token_chars(self):
        for bad in ("a b", "a<b>", "a.b", "a/b", "a=b", ""):
            with self.subTest(bad=bad):
                self.setUp()
                self.add_verification(f'google = "{bad}"\n')
                _, problems = load_content(self.root)
                self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
                self.assertIn("verification.google", problems[0].message)

    def add_expertise(self, body: str) -> None:
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text + "\n[expertise]\n" + body, encoding="utf-8", newline="\n")

    def test_expertise_lists_are_strlists(self):
        self.add_expertise('domains = ["PKI design"]\ntalks = ["Zero Trust"]\n')
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertEqual(data["site"]["expertise"]["domains"], ["PKI design"])
        for bad in ('"PKI design"', "[1, 2]"):
            with self.subTest(bad=bad):
                self.setUp()
                self.add_expertise(f"sectors = {bad}\n")
                _, problems = load_content(self.root)
                self.assertTrue(problems)
                for problem in problems:
                    self.assertEqual(problem.rule, "SCHEMA")
                    self.assertIn("expertise.sectors", problem.message)

    def add_security(self, body: str) -> None:
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text + "\n[security]\n" + body, encoding="utf-8", newline="\n")

    def test_security_table_optional(self):
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertNotIn("security", data["site"])
        self.setUp()
        self.add_security("private_reporting = true\n")
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertIs(data["site"]["security"]["private_reporting"], True)

    def test_security_unknown_key_rejected(self):
        self.add_security("email = true\n")
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("security", problems[0].message)
        self.assertIn("email", problems[0].message)

    def test_private_reporting_must_be_bool(self):
        for bad in ('"yes"', "1"):
            with self.subTest(bad=bad):
                self.setUp()
                self.add_security(f"private_reporting = {bad}\n")
                _, problems = load_content(self.root)
                self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
                self.assertIn("security.private_reporting", problems[0].message)

    def test_method_entries_require_term_and_text(self):
        base = 'method = [{ term = "Source", text = "Facts come from public repositories." }]'
        for bad in (
            'method = [{ text = "Facts come from public repositories." }]',
            'method = [{ term = "Source" }]',
            'method = ["Facts come from public repositories."]',
        ):
            with self.subTest(bad=bad):
                self.setUp()
                self.edit("content/site.toml", base, bad)
                _, problems = load_content(self.root)
                self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
                self.assertIn("copy.method", problems[0].message)

    def test_method_entry_unknown_key_rejected(self):
        base = 'text = "Facts come from public repositories." }]'
        bad = 'text = "Facts come from public repositories.", x = 1 }]'
        self.edit("content/site.toml", base, bad)
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("copy.method", problems[0].message)

    def test_expertise_unknown_key_rejected(self):
        self.add_expertise('certifications = ["x"]\n')
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("expertise", problems[0].message)
        self.assertIn("certifications", problems[0].message)

    def test_expertise_optional(self):
        data, problems = load_content(self.root)
        self.assertEqual(problems, [])
        self.assertNotIn("expertise", data["site"])

    def test_contact_github_without_trailing_slash_is_a_schema_problem(self):
        self.edit(
            "content/site.toml",
            'in/example"' + chr(10),
            'in/example"' + chr(10) + 'github = "https://github.com/trooperthorn"' + chr(10),
        )
        _, problems = load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"], problems)
        self.assertIn("contact.github", problems[0].message)

    def test_headings_are_prose_fields(self):
        data, _ = load_content(self.root)
        fields = {(f, p) for f, p, _ in prose_fields(data["site"], data["projects"])}
        self.assertIn(("content/site.toml", "headings.work"), fields)
        self.assertIn(("content/projects/demo-panel.toml", "headings.problem"), fields)


class ProseFieldsTest(ContentCase):
    def test_covers_every_prose_field(self):
        data, _ = load_content(self.root)
        fields = {(f, p) for f, p, _ in prose_fields(data["site"], data["projects"])}
        site = "content/site.toml"
        panel = "content/projects/demo-panel.toml"
        expected = {
            (site, "copy.pitch"),
            (site, "copy.how_i_build"),
            (site, "copy.about[0]"),
            (site, "copy.about[1]"),
            (site, "copy.method[0].term"),
            (site, "copy.method[0].text"),
            *((site, f"headings.{key}") for key in SITE_HEADING_KEYS),
            *((panel, f"headings.{key}") for key in (*FEATURED_HEADINGS, "decisions")),
            (panel, "summary"),
            (panel, "problem"),
            (panel, "why"),
            (panel, "built[0]"),
            (panel, "built[1]"),
            (panel, "known_limits[0]"),
            (panel, "claim[0].text"),
            (panel, "claim[1].text"),
            (panel, "claim[1].scope"),
            (panel, "claim[2].text"),
            (panel, "claim[2].scope"),
            (panel, "claim[2].verify"),
            ("content/projects/demo-fork.toml", "summary"),
        }
        self.assertEqual(fields, expected)

    def test_claim_verify_is_yielded(self):
        projects = {"x": {"claim": [{"text": "t", "verify": "by test"}]}}
        paths = [p for _, p, _ in prose_fields({}, projects)]
        self.assertEqual(paths, ["claim[0].text", "claim[0].verify"])


class ProseFieldsTolerantTest(ContentCase):
    def test_invalid_shapes_are_skipped(self):
        site = {"copy": "x"}
        projects = {"a": {"built": [1, "ok"], "summary": 5, "claim": {"text": "t"}}}
        expected = [("content/projects/a.toml", "built[1]", "ok")]
        self.assertEqual(list(prose_fields(site, projects)), expected)


class RealContentHeadingsTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_real_content_has_valid_statement_headings(self):
        data, problems = load_content(self.ROOT)
        self.assertEqual(problems, [])
        groups = [("site", data["site"].get("headings", {}), SITE_HEADING_KEYS)]
        for slug, project in sorted(data["projects"].items()):
            if project["tier"] == "featured" or "promote" in project:
                keys = list(FEATURED_HEADINGS)
                if project.get("decisions"):
                    keys.append("decisions")
                groups.append((slug, project.get("headings", {}), keys))
        self.assertGreaterEqual(len(groups), 8)
        for name, headings, keys in groups:
            for key in keys:
                with self.subTest(name=name, key=key):
                    text = headings.get(key)
                    self.assertIsInstance(text, str)
                    self.assertFalse(any(ch.isdigit() for ch in text), text)
                    self.assertNotIn("\u2014", text)
                    self.assertNotIn("?", text)
                    self.assertNotIn("](", text)
                    self.assertNotIn("http", text)
                    # The home page statements run long by design; project headings do not.
                    self.assertLessEqual(len(text), 110 if name == "site" else 80, text)

    def test_rendered_h2_text_has_no_digits_em_dash_or_question_mark(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                code = build.main(["--root", str(self.ROOT), "--out", str(out)])
            self.assertEqual(code, 0)
            pages = sorted(out.rglob("*.html"))
            self.assertGreaterEqual(len(pages), 8)
            seen = 0
            for page in pages:
                html = page.read_text(encoding="utf-8")
                for raw in re.findall(r"<h2[^>]*>(.*?)</h2>", html, re.DOTALL):
                    text = re.sub(r"<[^>]*>", "", raw)
                    seen += 1
                    with self.subTest(page=page.name, heading=text):
                        self.assertFalse(any(ch.isdigit() for ch in text), text)
                        self.assertNotIn("\u2014", text)
                        self.assertNotIn("?", text)
            self.assertGreater(seen, 20)


if __name__ == "__main__":
    unittest.main()

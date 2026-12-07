"""Content schema tests: the valid fixture loads clean; each violation is one SCHEMA problem."""

import shutil
import tempfile
import unittest
from pathlib import Path

from sitelib.content import load_content, path_error, prose_fields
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

    def test_path_error_helper(self):
        self.assertIsNone(path_error("docs/a.md"))
        self.assertIsNotNone(path_error(""))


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
            (site, "copy.method[0]"),
            (panel, "summary"),
            (panel, "problem"),
            (panel, "why"),
            (panel, "built[0]"),
            (panel, "built[1]"),
            (panel, "known_limits[0]"),
            (panel, "claim[0].text"),
            (panel, "claim[1].text"),
            (panel, "claim[1].scope"),
            ("content/projects/demo-fork.toml", "summary"),
        }
        self.assertEqual(fields, expected)

    def test_claim_verify_is_yielded(self):
        projects = {"x": {"claim": [{"text": "t", "verify": "by test"}]}}
        paths = [p for _, p, _ in prose_fields({}, projects)]
        self.assertEqual(paths, ["claim[0].text", "claim[0].verify"])


if __name__ == "__main__":
    unittest.main()

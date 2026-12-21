"""Pre-build gate tests: a base tree passes, and each mutation fails exactly one rule."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import check
from sitelib import prerules

BASE = Path(__file__).resolve().parent / "fixtures" / "check_pre" / "base"


def run(root: Path) -> tuple[int, list[str]]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = check.main(["--pre", "--root", str(root)])
    return code, out.getvalue().splitlines()


class PreCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        shutil.copytree(BASE, self.root)

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")

    def edit_facts(self, mutate) -> None:
        path = self.root / "data" / "facts.json"
        facts = json.loads(path.read_text(encoding="utf-8"))
        mutate(facts)
        path.write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8", newline="\n")

    def assert_only(self, rule: str) -> list[str]:
        code, lines = run(self.root)
        self.assertEqual(code, 1, lines)
        self.assertTrue(lines)
        for line in lines:
            self.assertTrue(line.startswith(rule + " "), lines)
        return lines


DEMO = "content/projects/demo-panel.toml"


class BaseTest(PreCase):
    def test_base_tree_passes_with_exit_zero(self):
        code, lines = run(self.root)
        self.assertEqual((code, lines), (0, []))

    def test_career_entry_may_hold_bare_numbers(self):
        self.edit("content/site.toml", 'note = "Self-reported."', 'note = "Ran 450 servers."')
        self.assertEqual(run(self.root), (0, []))

    def add_expertise(self, item: str) -> None:
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        body = f'\n[expertise]\nframeworks = ["{item}"]\n'
        path.write_text(text + body, encoding="utf-8", newline="\n")

    def test_expertise_scanned_for_em_dash_and_bare_numbers(self):
        self.add_expertise("NIST SP 800-53")
        self.assertEqual(run(self.root), (0, []))
        self.setUp()
        self.add_expertise("42 tools")
        lines = self.assert_only("BARE-NUMBER")
        self.assertIn("expertise.frameworks[0]", lines[0])

    def test_verification_token_with_digits_is_not_a_bare_number(self):
        path = self.root / "content" / "site.toml"
        text = path.read_text(encoding="utf-8")
        body = '\n[verification]\ngoogle = "42"\nbing = "ab42-cd_42"\n'
        path.write_text(text + body, encoding="utf-8", newline="\n")
        self.assertEqual(run(self.root), (0, []))

    def test_missing_facts_file_is_reported_once_as_schema(self):
        (self.root / "data" / "facts.json").unlink()
        lines = self.assert_only("SCHEMA")
        self.assertEqual(lines, ["SCHEMA data/facts.json: file is missing; run collect.py"])


class RuleFixtureTest(PreCase):
    def test_schema(self):
        self.edit(DEMO, 'kind = "integration"', 'kind = "gadget"')
        lines = self.assert_only("SCHEMA")
        self.assertIn(f"SCHEMA {DEMO}: ", lines[0])

    def test_token(self):
        self.edit(DEMO, "{n:ha_int_demo.tests.functions}", "{n:ha_int_demo.tests.missing}")
        lines = self.assert_only("TOKEN")
        self.assertEqual(len(lines), 1)
        self.assertIn("{n:ha_int_demo.tests.missing}", lines[0])

    def test_bare_number(self):
        self.edit(DEMO, "A reader task with", "A reader task with 117 commands and")
        lines = self.assert_only("BARE-NUMBER")
        self.assertEqual(len(lines), 1)
        self.assertIn("117", lines[0])

    def test_bare_number_in_heading(self):
        old = 'claims = "Each claim names its code, and its test where one exists"'
        self.edit(DEMO, old, 'claims = "Ran 117 checks"')
        lines = self.assert_only("BARE-NUMBER")
        self.assertIn("117", lines[0])

    def test_home_description_is_scanned_for_bare_numbers(self):
        self.edit("content/site.toml", "[copy]\n", '[copy]\nhome_description = "Ran 42 checks."\n')
        lines = self.assert_only("BARE-NUMBER")
        self.assertIn("42", lines[0])
        self.assertIn("copy.home_description", lines[0])

    METHOD_OLD = 'text = "Facts come from public repositories."'

    def test_method_entry_text_scanned_for_bare_numbers(self):
        self.edit("content/site.toml", self.METHOD_OLD, 'text = "Ran 42 checks."')
        lines = self.assert_only("BARE-NUMBER")
        self.assertEqual(len(lines), 1)
        self.assertIn("42", lines[0])
        self.assertIn("copy.method[0].text", lines[0])

    def test_method_entry_token_still_resolves(self):
        good = 'text = "Facts cover {n:agg.shown_repos} repositories."'
        self.edit("content/site.toml", self.METHOD_OLD, good)
        self.assertEqual(run(self.root), (0, []))
        self.setUp()
        bad = 'text = "Facts cover {n:agg.missing} repositories."'
        self.edit("content/site.toml", self.METHOD_OLD, bad)
        lines = self.assert_only("TOKEN")
        self.assertIn("{n:agg.missing}", lines[0])

    def test_claims_intro_bare_number_rejected(self):
        self.edit("content/site.toml", "[copy]\n", '[copy]\nclaims_intro = "Ran 42 checks."\n')
        lines = self.assert_only("BARE-NUMBER")
        self.assertIn("42", lines[0])
        self.assertIn("copy.claims_intro", lines[0])

    SUMMARY = 'summary = "Talks to a demo alarm panel over a serial line."\n'

    def test_description_over_160_reported(self):
        self.edit(DEMO, self.SUMMARY, self.SUMMARY + f'description = "{"word " * 33}"\n')
        lines = self.assert_only("DESCRIPTION-LENGTH")
        self.assertEqual(len(lines), 1)
        self.assertIn("demo-panel.toml", lines[0])

    def test_promotable_table_project_summary_is_checked(self):
        # A table project with a promote block can take a featured slot and get a page.
        long = "word " * 33
        projects = {
            "kiosk": {"tier": "table", "summary": long, "promote": {"when_paths": ["README.md"]}},
            "plain": {"tier": "table", "summary": long},
        }
        problems = prerules.check_description_length({}, projects)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("kiosk", problems[0].file)

    def add_to_site(self, table: str) -> None:
        path = self.root / "content" / "site.toml"
        path.write_text(path.read_text("utf-8") + table, encoding="utf-8", newline="\n")

    def test_long_private_description_reported(self):
        self.add_to_site(
            '\n[[private]]\nslug = "quiet"\ntitle = "Quiet"\nsummary = "It helps."\n'
            f'purpose = "It helps."\nfeatures = ["It helps."]\ndescription = "{"word " * 33}"\n'
        )
        self.assertIn("private[0]", self.assert_only("DESCRIPTION-LENGTH")[0])

    RISK = (
        '\n[[risk]]\nrisk = "It could."\ndecision = "accept"\ntreatment = "I accepted it."\n'
        'remains = "It still could."\nproject = "demo-fork"\n'
    )

    PRIVATE = (
        '\n[[private]]\nslug = "quiet"\ntitle = "Quiet"\nsummary = "It helps."\n'
        'description = "It helps."\npurpose = "{}"\nfeatures = ["{}"]\n'
    )

    def test_private_entry_may_not_link(self):
        link = "See [it](https://github.com/trooperthorn/quiet)."
        self.add_to_site(self.PRIVATE.format("It helps.", link))
        self.assertIn("private[0].features[0]", self.assert_only("SCHEMA")[0])

    def test_new_prose_fields_are_scanned_for_bare_numbers(self):
        self.add_to_site(
            self.PRIVATE.format("It ran 42 checks.", "It helps.")
            + '\n[[leadership]]\narea = "Budget"\ntext = "I owned 43 budgets."\n'
            + self.RISK.replace("It could.", "It could, 44 times.").replace("-fork", "-panel")
        )
        self.edit(DEMO, self.SUMMARY, self.SUMMARY + 'discipline = "Rule 45"\n')
        self.edit(DEMO, "rank = 1\n", 'rank = 1\nbrief = "It refuses 46 commands."\n')
        lines = self.assert_only("BARE-NUMBER")
        for number in ("42", "43", "44", "45", "46"):
            self.assertTrue(any(number in line for line in lines), (number, lines))

    def test_risk_row_without_claim_needs_a_project_page(self):
        self.add_to_site(self.RISK)
        self.assertIn("needs a claim", self.assert_only("RISK-LINK")[0])

    def test_risk_claim_of_the_wrong_type_is_a_schema_problem(self):
        self.add_to_site(self.RISK + 'claim = ["x"]\n')
        self.assertIn("claim", self.assert_only("SCHEMA")[0])

    def test_description_at_160_passes(self):
        self.edit(DEMO, self.SUMMARY, self.SUMMARY + f'description = "{"a" * 160}"\n')
        self.assertEqual(run(self.root), (0, []))

    def test_long_summary_without_description_reported(self):
        self.edit(DEMO, "Talks to a demo alarm panel over a serial line.", "Talks " + "to " * 60)
        lines = self.assert_only("DESCRIPTION-LENGTH")
        self.assertIn("summary", lines[0])

    def test_long_home_description_reported(self):
        long = "word " * 33
        self.edit("content/site.toml", "[copy]\n", f'[copy]\nhome_description = "{long}"\n')
        lines = self.assert_only("DESCRIPTION-LENGTH")
        self.assertIn("copy.home_description", lines[0])

    def test_project_description_scanned_for_bare_numbers(self):
        self.edit(DEMO, self.SUMMARY, self.SUMMARY + 'description = "Ran 42 checks."\n')
        lines = self.assert_only("BARE-NUMBER")
        self.assertIn("42", lines[0])
        self.assertIn("description", lines[0])

    def test_page_title_scanned_for_em_dash(self):
        self.edit(DEMO, self.SUMMARY, self.SUMMARY + 'page_title = "Demo \u2014 panel"\n')
        lines = self.assert_only("SCHEMA")
        self.assertIn("em dash", lines[0])
        self.assertIn("page_title", lines[0])

    def test_home_title_em_dash_rejected(self):
        self.edit("content/site.toml", "[copy]\n", '[copy]\nhome_title = "Pat \u2014 Engineer"\n')
        lines = self.assert_only("SCHEMA")
        self.assertIn("em dash", lines[0])

    def test_person_field_scanned_for_em_dash(self):
        bad = 'field = "identity \u2014 PKI"\nsite_repo = "'
        self.edit("content/site.toml", 'site_repo = "', bad)
        lines = self.assert_only("SCHEMA")
        self.assertIn("em dash", lines[0])

    def test_focus_terms_scanned_for_em_dash(self):
        bad = 'focus = ["PKI \u2014 smart card"]\nsite_repo = "'
        self.edit("content/site.toml", 'site_repo = "', bad)
        lines = self.assert_only("SCHEMA")
        self.assertIn("em dash", lines[0])
        self.assertIn("person.focus[0]", lines[0])

    def test_focus_terms_scanned_for_bare_numbers(self):
        bad = 'focus = ["Ran 42 checks"]\nsite_repo = "'
        self.edit("content/site.toml", 'site_repo = "', bad)
        lines = self.assert_only("BARE-NUMBER")
        self.assertIn("42", lines[0])
        self.assertIn("person.focus[0]", lines[0])

    def test_malformed_token(self):
        self.edit(DEMO, "{n:ha_int_demo.tests.functions}", "{n:ha_int_demo.tests.functions }")
        lines = self.assert_only("TOKEN")
        self.assertIn("malformed", lines[0])

    def test_claim_enforced_stale_anchor_path(self):
        old = 'path = "custom_components/demo/ws.py"\nanchor'
        new = 'path = "custom_components/demo/o.py"\nanchor'
        self.edit(DEMO, old, new)
        moved = {"custom_components/demo/o.py": True}
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"]["paths"].update(moved))
        lines = self.assert_only("CLAIM-ENFORCED")
        self.assertIn("different path", lines[0])

    def test_authorship_phrases(self):
        for phrase in ("handwritten", "single-handedly", "I review every", "ENTIRELY BY ME"):
            with self.subTest(phrase=phrase):
                self.assertTrue(prerules._SOLE_AUTHORSHIP.search(f"It is {phrase} here."))
        for fine in ("Covers every linear path.", "Written entirely by members."):
            self.assertIsNone(prerules._SOLE_AUTHORSHIP.search(fine))

    def test_claim_scope_advisory(self):
        self.edit(DEMO, 'scope = "No test asserts this yet."\n', "")
        self.edit(DEMO, 'status = "intent"', 'status = "advisory"')
        self.assertIn("needs scope", self.assert_only("CLAIM-SCOPE")[0])

    def test_unparseable_facts_is_schema(self):
        (self.root / "data" / "facts.json").write_text("{", encoding="utf-8")
        self.assert_only("SCHEMA")

    def test_authorship(self):
        self.edit(DEMO, "Only one panel per instance.", "Every Line is Hand-Written by me.")
        self.assertEqual(len(self.assert_only("AUTHORSHIP")), 2)

    def test_claim_enforced_without_test(self):
        table = '[claim.test]\npath = "tests/test_ws.py"\nname = "test_non_owner_refused"\n'
        self.edit(DEMO, table, "")
        lines = self.assert_only("CLAIM-ENFORCED")
        self.assertIn("has no test", lines[0])

    def test_claim_enforced_unresolved_anchor(self):
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"]["anchors"].pop("ws-gating.code"))
        lines = self.assert_only("CLAIM-ENFORCED")
        self.assertIn("code anchor is not resolved", lines[0])

    def test_claim_enforced_repo_missing_from_facts(self):
        self.edit_facts(lambda f: f["repos"].pop("ha_int_demo"))
        code, lines = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual({line.split()[0] for line in lines}, {"TOKEN", "CLAIM-ENFORCED"})

    def test_claim_scope_intent(self):
        self.edit(DEMO, 'scope = "No test asserts this yet."\n', "")
        lines = self.assert_only("CLAIM-SCOPE")
        self.assertIn("needs scope", lines[0])

    def test_claim_scope_unverified(self):
        self.edit(DEMO, 'status = "intent"', 'status = "unverified"')
        lines = self.assert_only("CLAIM-SCOPE")
        self.assertIn("needs verify", lines[0])

    def test_known_limits(self):
        self.edit(DEMO, 'known_limits = ["Only one panel per instance."]', "known_limits = []")
        lines = self.assert_only("KNOWN-LIMITS")
        message = "featured project needs a non-empty known_limits"
        self.assertEqual(lines, [f"KNOWN-LIMITS {DEMO}: {message}"])

    def test_every_problem_is_reported_in_one_run(self):
        self.edit(DEMO, 'kind = "integration"', 'kind = "gadget"')
        self.edit(DEMO, 'known_limits = ["Only one panel per instance."]', "known_limits = []")
        code, lines = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual({line.split()[0] for line in lines}, {"SCHEMA", "KNOWN-LIMITS"})


class OutputFormatTest(PreCase):
    def test_lines_are_rule_file_colon_message(self):
        self.edit(DEMO, "A reader task with", "A reader task with 117 commands and")
        _, lines = run(self.root)
        self.assertRegex(lines[0], r"^[A-Z-]+ [^ :]+: .+$")

    def test_post_without_dist_fails(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check.main(["--post", "--root", str(self.root)]), 1)

    def test_pre_and_post_are_exclusive_and_required(self):
        for argv in ([], ["--pre", "--post"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                check.main(argv)


class BareNumberRuleTest(unittest.TestCase):
    def test_allowed_forms(self):
        allowed = [
            "Since 2024 and 1990 and 2099.",
            "Released 2026-12-06 today.",
            "Version 2026.12 and 1.2.3 and 3.14159.",
            "See CWE-295 and CWE-20 and NIST 800-53 controls.",
            "Use `117 commands` in a span and `{n:x.y}` too.",
            "Only 9 items and 0 errors.",
            "Runs at 115200 baud, 64 KB, 250 ms, 30 seconds, 24 hours, 7 days, 16 digits.",
            "Width 120px and 95% done, 10-minute window, 4096 bytes.",
            "Listens on port 8123 as uid 1000 returning HTTP 404 from v12.",
            "A token {n:ha_int_demo.tests.functions} is fine.",
            "A [link](https://github.com/trooperthorn/ha_int_demo/pull/123) label.",
            "Maps to SC-28 and AC-17 and NIST SP 800-171.",
            "Uses SHA256 and x117 here.",
        ]
        for text in allowed:
            with self.subTest(text=text):
                self.assertEqual(prerules.bare_numbers(text), [])

    def test_rejected_forms(self):
        rejected = {
            "It has 117 commands.": ["117"],
            "Handles 1,200 requests and 450 users": ["1,200", "450"],
            "In 1989 and 2100 things": ["1989", "2100"],
            "Took 50 sessions": ["50"],
            "We support 450 devices": ["450"],
            "Report 300 findings": ["300"],
            "Import 20 modules": ["20"],
            "Export 50 rows": ["50"],
            "A fluid 55 units": ["55"],
            "Dev 117 builds": ["117"],
            "Uses SHA-256 and RS-232": ["256", "232"],
            "(117) commands": ["117"],
            "A [label 117](https://github.com/trooperthorn/x) here": ["117"],
        }
        for text, expected in rejected.items():
            with self.subTest(text=text):
                self.assertEqual(prerules.bare_numbers(text), expected)


if __name__ == "__main__":
    unittest.main()

"""Drift report tests: changed tokens, sha changes and repo set changes render exact Markdown."""

import contextlib
import copy
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import drift

SITE = Path(__file__).resolve().parent / "fixtures" / "site_basic"
EM_DASH = "\u2014"
OLD_SHA = "0123456789abcdef0123456789abcdef01234567"
NEW_SHA = "fedcba9876543210fedcba9876543210fedcba98"

EXPECTED = """# Facts drift

| Token | Old | New | File and field |
| --- | --- | --- | --- |
| `{n:ha_int_demo.tests.functions}` | 14 | 20 | `content/projects/demo-panel.toml` `built[0]` |

## Repositories with a new sha

- `ha_int_demo`: `0123456` to `fedcba9`

## Repositories added to public_repos

- `ha_int_new`
"""


def run(old: Path, new: Path, root: Path) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = drift.main([str(old), str(new), "--root", str(root)])
    return code, out.getvalue()


class DriftCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        shutil.copytree(SITE, self.root)
        self.old = json.loads((SITE / "data" / "facts.json").read_text(encoding="utf-8"))
        self.new = copy.deepcopy(self.old)

    def write(self, name: str, facts: dict) -> Path:
        path = Path(self._tmp.name) / name
        path.write_text(json.dumps(facts), encoding="utf-8", newline="\n")
        return path

    def run_drift(self) -> tuple[int, str]:
        return run(self.write("old.json", self.old), self.write("new.json", self.new), self.root)

    def change_all(self) -> None:
        self.new["repos"]["ha_int_demo"]["tests"]["functions"] = 20
        self.new["repos"]["ha_int_demo"]["sha"] = NEW_SHA
        self.new["public_repos"] = sorted([*self.new["public_repos"], "ha_int_new"])

    def test_changes_render_exact_markdown(self):
        self.change_all()
        code, text = self.run_drift()
        self.assertEqual(code, 0)
        self.assertEqual(text, EXPECTED)

    def test_unchanged_token_is_not_listed(self):
        self.change_all()
        self.assertNotIn("agg.shown_repos", self.run_drift()[1])

    def test_identical_facts_report_no_change(self):
        code, text = self.run_drift()
        self.assertEqual(code, 0)
        self.assertEqual(text, "# Facts drift\n\n" + drift.NO_CHANGE + "\n")

    def test_removed_repo_is_listed(self):
        self.new["public_repos"] = ["ha_int_demo", "ha_int_demo_fork"]
        text = self.run_drift()[1]
        self.assertIn("## Repositories removed from public_repos\n\n- `ha_int_scratch`\n", text)
        self.assertIn(drift.NO_CHANGE, text)

    def test_removed_value_shows_missing(self):
        del self.new["repos"]["ha_int_demo"]["tests"]
        text = self.run_drift()[1]
        self.assertIn("| `{n:ha_int_demo.tests.functions}` | 14 | missing |", text)

    def test_output_is_sorted_and_stable(self):
        self.change_all()
        self.new["aggregates"]["shown_repos"] = 3
        self.new["public_repos"] = sorted([*self.new["public_repos"], "ha_int_aaa"])
        first = self.run_drift()[1]
        self.assertEqual(first, self.run_drift()[1])
        rows = [line for line in first.splitlines() if line.startswith("| `")]
        self.assertEqual(rows, sorted(rows))
        self.assertEqual(len(rows), 2)
        self.assertLess(first.index("ha_int_aaa"), first.index("ha_int_new"))
        self.assertNotIn(EM_DASH, first)

    def test_repo_in_only_one_facts_file_shows_missing_sha(self):
        self.new["repos"]["ha_int_added"] = {"sha": NEW_SHA}
        del self.new["repos"]["ha_int_demo"]
        text = self.run_drift()[1]
        self.assertIn("- `ha_int_added`: `missing` to `fedcba9`\n", text)
        self.assertIn("- `ha_int_demo`: `0123456` to `missing`\n", text)

    def test_unreadable_facts_exit_one(self):
        code, text = run(self.root / "missing.json", self.write("new.json", self.new), self.root)
        self.assertEqual((code, text), (1, ""))


if __name__ == "__main__":
    unittest.main()

"""Scaffold sanity checks: the shared library imports and the architecture doc exists."""

import tomllib
import unittest
from pathlib import Path

import sitelib

ROOT = Path(__file__).resolve().parent.parent


class ScaffoldTest(unittest.TestCase):
    def test_sitelib_imports_from_tools(self):
        self.assertEqual(sitelib.REPO_ROOT_MARKER, "docs/ARCHITECTURE.md")
        self.assertTrue((ROOT / sitelib.REPO_ROOT_MARKER).is_file())

    def test_authors_toml_parses(self):
        data = tomllib.loads((ROOT / "tools" / "authors.toml").read_text(encoding="utf-8"))
        self.assertEqual(set(data["classes"]), {"owner", "agent", "bot"})


if __name__ == "__main__":
    unittest.main()

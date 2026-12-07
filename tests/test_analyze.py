"""Local analysis tests: each fixture tree is built in a temporary directory."""

import tempfile
import unittest
from pathlib import Path

from sitelib import analyze


class TreeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def put(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


class CountTestsTest(TreeCase):
    def test_python_module_and_class_level(self):
        self.put(
            "tests/test_a.py",
            "def test_one(): pass\n"
            "async def test_two(): pass\n"
            "def helper(): pass\n"
            "class T:\n"
            "    def test_three(self): pass\n"
            "    async def test_four(self): pass\n"
            "    def not_a_test(self): pass\n",
        )
        self.put("tests/unit/test_b.py", "def test_five(): pass\n")
        self.put("src/test_outside.py", "def test_ignored(): pass\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result, {"method": "python-ast", "files": 2, "functions": 5, "skipped": 0})

    def test_syntax_error_file_is_skipped_and_reported(self):
        self.put("tests/test_ok.py", "def test_a(): pass\n")
        self.put("tests/test_bad.py", "def test_b(:\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result["functions"], 1)
        self.assertEqual(result["skipped"], 1)

    def test_typescript_calls(self):
        self.put("src/a.test.ts", "it('x', () => {});\ntest('y', () => {});\nlet audit = 1;\n")
        self.put("src/b.spec.ts", "describe('d', () => { it('z', () => {}); });\n")
        self.put("test/c.ts", "test('w', () => {});\n")
        self.put("src/plain.ts", "it('not counted', () => {});\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result["method"], "ts-regex")
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["functions"], 4)

    def test_combined_method(self):
        self.put("tests/test_a.py", "def test_a(): pass\n")
        self.put("web/x.test.ts", "it('a', () => {});\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result["method"], "python-ast+ts-regex")
        self.assertEqual(result["functions"], 2)

    def test_no_tests(self):
        self.assertIsNone(analyze.count_tests(self.root)["method"])


class ManifestTest(TreeCase):
    def test_fields_read(self):
        self.put(
            "custom_components/zeta/manifest.json",
            '{"domain": "zeta", "version": "1"}',
        )
        self.put(
            "custom_components/alpha/manifest.json",
            '{"domain": "alpha", "version": "2.0", "iot_class": "local_polling",'
            ' "quality_scale": "silver", "requirements": ["x==1"], "dependencies": ["http"]}',
        )
        self.assertEqual(
            analyze.manifest(self.root),
            {
                "domain": "alpha",
                "version": "2.0",
                "iot_class": "local_polling",
                "quality_scale": "silver",
                "requirements": ["x==1"],
                "dependencies": ["http"],
            },
        )

    def test_absent_is_none(self):
        self.assertIsNone(analyze.manifest(self.root))


class AppConfigTest(TreeCase):
    def test_flags_booleans_lists_and_nested(self):
        self.put(
            "probe/config.yaml",
            "name: Probe  # comment\n"
            "slug: probe\n"
            "host_network: true\n"
            "privileged:\n"
            "  - NET_ADMIN\n"
            "  - SYS_ADMIN\n"
            "apparmor: false\n"
            "hassio_role: manager\n"
            "map:\n"
            "  - homeassistant_config:rw\n"
            "options:\n"
            "  ingress: true\n"
            "  host_network: true\n"
            "  full_access: true\n",
        )
        result = analyze.app_configs(self.root)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["path"], "probe/config.yaml")
        self.assertEqual(
            result[0]["flags"],
            {
                "host_network": True,
                "privileged": ["NET_ADMIN", "SYS_ADMIN"],
                "apparmor": False,
                "hassio_role": "manager",
                "homeassistant_config": "rw",
            },
        )

    def test_nested_key_alone_is_not_picked_up(self):
        self.put("a/config.yaml", "slug: a\nschema:\n  ingress: bool\n  privileged: str\n")
        self.assertEqual(analyze.app_configs(self.root)[0]["flags"], {})

    def test_config_without_slug_is_ignored(self):
        self.put("b/config.yaml", "name: not an app\nhost_network: true\n")
        self.assertEqual(analyze.app_configs(self.root), [])


class QualityTest(TreeCase):
    def test_absent_is_none(self):
        self.assertIsNone(analyze.quality(self.root))

    def test_scalar_form_with_comments(self):
        self.put(
            "quality_scale.yaml",
            "# header comment\n"
            "rules:\n"
            "  # bronze\n"
            "  action-setup: done  # trailing\n"
            "  appropriate-polling: exempt\n"
            "  test-before-setup: todo\n"
            "  config-flow: done\n",
        )
        self.assertEqual(analyze.quality(self.root), {"done": 2, "exempt": 1, "todo": 1})

    def test_mapping_form(self):
        self.put(
            "quality_scale.yaml",
            "rules:\n"
            "  action-setup:\n"
            "    status: done\n"
            "    comment: all good  # note\n"
            "  docs:\n"
            "    status: exempt\n"
            "    comment: 'status: todo is not a status here'\n"
            "  other:\n"
            "    status: todo\n",
        )
        self.assertEqual(analyze.quality(self.root), {"done": 1, "exempt": 1, "todo": 1})

    def test_mixed_forms(self):
        self.put(
            "quality_scale.yaml",
            "rules:\n"
            "  a: done\n"
            "  b:\n"
            "    status: exempt\n"
            "  # c: todo\n"
            "  d:\n"
            "    status: todo\n"
            "  e: done\n",
        )
        self.assertEqual(analyze.quality(self.root), {"done": 2, "exempt": 1, "todo": 1})


class CoverageGateTest(TreeCase):
    PYPROJECT = "[tool.coverage.report]\nfail_under = 85\n"

    def test_pyproject_with_cov_workflow(self):
        self.put("pyproject.toml", self.PYPROJECT)
        self.put(
            ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest --cov=x\n"
        )
        self.assertEqual(analyze.coverage_gate(self.root), 85)

    def test_pyproject_without_cov_workflow_is_none(self):
        self.put("pyproject.toml", self.PYPROJECT)
        self.put(".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest\n")
        self.assertIsNone(analyze.coverage_gate(self.root))

    def test_no_workflows_is_none(self):
        self.put("pyproject.toml", self.PYPROJECT)
        self.assertIsNone(analyze.coverage_gate(self.root))

    def test_cov_fail_under_in_workflow(self):
        self.put(
            ".github/workflows/ci.yml",
            "steps:\n  - run: pytest --cov=pkg --cov-fail-under=90\n",
        )
        self.assertEqual(analyze.coverage_gate(self.root), 90)

    def test_coveragerc(self):
        self.put(".coveragerc", "[report]\nfail_under = 70\n")
        self.put(".github/workflows/ci.yml", "steps:\n  - run: python -m pytest --cov\n")
        self.assertEqual(analyze.coverage_gate(self.root), 70)


if __name__ == "__main__":
    unittest.main()

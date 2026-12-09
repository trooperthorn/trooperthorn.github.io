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
        self.put("src/helper.py", "def test_ignored(): pass\n")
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
        self.assertEqual(result["method"], "js-regex")
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["functions"], 4)

    def test_combined_method(self):
        self.put("tests/test_a.py", "def test_a(): pass\n")
        self.put("web/x.test.ts", "it('a', () => {});\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result["method"], "python-ast+js-regex")
        self.assertEqual(result["functions"], 2)

    def test_pytest_and_jest_discovery(self):
        py = "def test_a(): pass\ndef test_b(): pass\n"
        self.put("tools/test_tools.py", py)
        self.put("apps/x/test_y.py", "def test_c(): pass\n")
        self.put("pkg/z_test.py", py)
        self.put("tests/test_a.py", "def test_d(): pass\n")
        self.put("tests/conftest.py", "def fixture(): pass\n")
        self.put("src/a.test.js", "it('a', () => {});\n")
        self.put("src/b.spec.mjs", "test('b', () => {});\ntest('c', () => {});\n")
        self.put("test/c.ts", "it('d', () => {});\n")
        self.put("__tests__/d.jsx", "it('e', () => {});\n")
        self.put("node_modules/pkg/e.test.js", "it('x', () => {});\n")
        self.put("dist/f.test.js", "it('x', () => {});\n")
        self.put(".hidden/g.test.js", "it('x', () => {});\n")
        self.put("vendor/h_test.py", "def test_x(): pass\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result["method"], "python-ast+js-regex")
        self.assertEqual(result["files"], 8)
        self.assertEqual(result["functions"], 11)
        self.assertEqual(result["skipped"], 0)
        files = analyze._walk(self.root, skip_hidden=True)
        self.assertEqual(analyze.count_python_tests(self.root, files), (4, 6, 0))
        self.assertEqual(analyze.count_js_tests(self.root, files), (4, 5, 0))

    def test_name_rule_alone_counts_outside_tests_folder(self):
        self.put("pkg/z_test.py", "def test_a(): pass\n")
        self.put("pkg/test_q.py", "def test_b(): pass\n")
        self.put("pkg/helper.py", "def test_c(): pass\n")
        result = analyze.count_tests(self.root)
        self.assertEqual((result["files"], result["functions"]), (2, 2))

    def test_file_matching_both_python_rules_counts_once(self):
        self.put("tests/unit/z_test.py", "def test_a(): pass\n")
        result = analyze.count_tests(self.root)
        self.assertEqual(result, {"method": "python-ast", "files": 1, "functions": 1, "skipped": 0})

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


SHA = "a" * 40


def _wf(uses: str) -> str:
    return f"jobs:\n  b:\n    steps:\n      - uses: {uses}\n"


class ControlsTest(TreeCase):
    def test_no_workflows(self):
        self.assertEqual(analyze.workflows(self.root), [])
        self.assertIsNone(analyze.controls(self.root)["actions_sha_pinned"])

    def test_workflow_names_sorted(self):
        self.put(".github/workflows/b.yaml", "x: 1\n")
        self.put(".github/workflows/a.yml", "x: 1\n")
        self.assertEqual(analyze.workflows(self.root), ["a.yml", "b.yaml"])

    def test_all_pinned_true(self):
        self.put(".github/workflows/a.yml", _wf(f"actions/checkout@{SHA} # v4"))
        self.assertIs(analyze.controls(self.root)["actions_sha_pinned"], True)

    def test_tag_pinned_false(self):
        self.put(".github/workflows/a.yml", _wf(f"actions/checkout@{SHA}"))
        self.put(".github/workflows/b.yml", _wf("actions/setup-python@v5"))
        self.assertIs(analyze.controls(self.root)["actions_sha_pinned"], False)

    def test_local_and_docker_ignored(self):
        self.put(".github/workflows/a.yml", _wf("./.github/actions/x") + _wf("docker://alpine:3"))
        self.assertIs(analyze.controls(self.root)["actions_sha_pinned"], True)

    def _attestation(self, body: str):
        self.put(".github/workflows/a.yml", body)
        return analyze.controls(self.root)["attestation"]

    def test_attest_build_provenance_counts(self):
        wf = _wf("actions/attest-build-provenance@v2")
        self.assertIs(self._attestation(wf), True)

    def test_actions_attest_counts(self):
        self.assertIs(self._attestation(_wf("actions/attest@v1")), True)

    def test_gh_attestation_verify_counts(self):
        wf = "steps:\n  - run: gh attestation verify SHA256SUMS --repo o/r\n"
        self.assertIs(self._attestation(wf), True)

    def test_attest_sbom_alone_does_not_count(self):
        self.assertIs(self._attestation(_wf("actions/attest-sbom@v1")), False)

    def test_bare_attest_word_does_not_count(self):
        wf = "steps:\n  - name: attest the build\n    run: echo attest\n"
        self.assertIs(self._attestation(wf), False)

    def test_attest_mention_outside_uses_does_not_count(self):
        for wf in (
            "steps:\n  - run: echo actions/attest@v1\n",
            "steps:\n  - name: actions/attest-build-provenance@v2\n    run: echo hi\n",
            "steps:\n  - uses: someorg/actions/attest@v1\n",
        ):
            with self.subTest(wf=wf):
                self.assertIs(self._attestation(wf), False)

    def test_commented_attest_step_does_not_count(self):
        wf = "steps:\n  # - uses: actions/attest-build-provenance@v2\n  - run: echo hi\n"
        self.assertIs(self._attestation(wf), False)

    def test_each_control_detected_and_absent(self):
        self.put(".github/workflows/a.yml", _wf("actions/checkout@v4"))
        empty = analyze.controls(self.root)
        self.assertFalse(any(v for k, v in empty.items() if k != "actions_sha_pinned"))
        self.put(
            ".github/workflows/s.yml",
            "steps:\n"
            "  - uses: github/codeql-action/analyze@v3\n"
            "  - run: bandit -r src\n"
            "  - uses: anchore/sbom-action@v0\n"
            "  - uses: actions/attest-build-provenance@v1\n"
            "  - run: grype dir:. --fail-on high\n",
        )
        self.put(".github/dependabot.yml", "version: 2\n")
        self.put(".github/SECURITY.md", "x\n")
        found = analyze.controls(self.root)
        keys = ("dependabot", "codeql", "bandit", "grype_gate", "sbom", "attestation")
        keys += ("security_md",)
        for key in keys:
            self.assertIs(found[key], True, key)

    def test_grype_needs_fail_on_and_scan_action_may_not_disable(self):
        self.put(".github/workflows/a.yml", "steps:\n  - run: grype dir:.\n")
        self.assertIs(analyze.controls(self.root)["grype_gate"], False)
        self.put(".github/workflows/b.yml", "steps:\n  - uses: anchore/scan-action@v3\n")
        self.assertIs(analyze.controls(self.root)["grype_gate"], True)
        self.put(
            ".github/workflows/b.yml",
            "steps:\n  - uses: anchore/scan-action@v3\n    with:\n      fail-build: false\n",
        )
        self.assertIs(analyze.controls(self.root)["grype_gate"], False)

    def test_commented_uses_is_ignored(self):
        self.put(".github/workflows/a.yml", f"# - uses: a/b@v1\n{_wf(f'a/b@{SHA}')}")
        self.assertIs(analyze.controls(self.root)["actions_sha_pinned"], True)

    def test_security_md_at_root(self):
        self.put("SECURITY.md", "x\n")
        self.assertIs(analyze.controls(self.root)["security_md"], True)


class ProbeTest(TreeCase):
    SRC = (
        "@app.route('/a')\n"
        "def a(): helper(); helper()\n"
        "@route\n"
        "async def b(): obj.helper()\n"
        "@app.route('/c')\n"
        "def c(): pass\n"
    )

    def run_probe(self, method, arg, path="m.py"):
        self.put("m.py", self.SRC)
        return analyze.probes(self.root, [{"id": "p", "path": path, "method": method, "arg": arg}])

    def test_ast_decorated(self):
        self.assertEqual(self.run_probe("ast_decorated", "route"), ({"p": 3}, []))

    def test_ast_call_count(self):
        self.assertEqual(self.run_probe("ast_call_count", "helper"), ({"p": 3}, []))

    def test_regex_count(self):
        self.assertEqual(self.run_probe("regex_count", r"def \w+"), ({"p": 3}, []))

    def test_literal_count(self):
        self.assertEqual(self.run_probe("literal_count", "helper"), ({"p": 3}, []))

    def test_missing_file_reports_probe(self):
        values, problems = self.run_probe("literal_count", "x", path="nope.py")
        self.assertEqual(values, {})
        self.assertEqual([p.rule for p in problems], ["PROBE"])

    def test_bad_method_bad_regex_and_bad_syntax(self):
        self.assertEqual(self.run_probe("magic", "x")[0], {})
        self.assertEqual(self.run_probe("magic", "x")[1][0].rule, "PROBE")
        self.assertEqual(self.run_probe("regex_count", "(")[1][0].rule, "PROBE")
        self.put("bad.py", "def (:\n")
        values, problems = analyze.probes(
            self.root, [{"id": "q", "path": "bad.py", "method": "ast_call_count", "arg": "f"}]
        )
        self.assertEqual((values, problems[0].rule), ({}, "PROBE"))

    def test_path_traversal_reports_probe(self):
        self.assertEqual(self.run_probe("literal_count", "x", path="../m.py")[1][0].rule, "PROBE")


class AnchorTest(TreeCase):
    PY = (
        "import os\n"
        "\n"
        "def gate(x):\n"
        "    if x:\n"
        "        return 'UNIQUE_MARK'\n"
        "    return 'dup'\n"
        "\n"
        "def other():\n"
        "    return 'dup'\n"
        "\n"
        "async def test_gate_refuses():\n"
        "    assert gate(0)\n"
    )
    TS = (
        "describe('x', () => {\n"
        "  it('single quoted', () => {});\n"
        '  test("double quoted", () => {});\n'
        "});\n"
    )

    def resolve(self, **claim):
        self.put("src/m.py", self.PY)
        self.put("t.test.ts", self.TS)
        return analyze.anchors(self.root, "repo", SHA, [{"id": "c", **claim}])

    def test_unique_literal_gives_function_range_and_url(self):
        found, problems = self.resolve(code={"path": "src/m.py", "anchor": "UNIQUE_MARK"})
        self.assertEqual(problems, [])
        self.assertEqual(
            found["c.code"],
            {
                "path": "src/m.py",
                "start": 3,
                "end": 6,
                "url": f"https://github.com/trooperthorn/repo/blob/{SHA}/src/m.py#L3-L6",
            },
        )

    def test_duplicate_and_missing_literal_report_anchor(self):
        for anchor in ("'dup'", "ABSENT"):
            found, problems = self.resolve(code={"path": "src/m.py", "anchor": anchor})
            self.assertEqual(found, {})
            self.assertEqual([p.rule for p in problems], ["ANCHOR"])

    def test_python_test_name(self):
        found, _ = self.resolve(test={"path": "src/m.py", "name": "test_gate_refuses"})
        self.assertEqual((found["c.test"]["start"], found["c.test"]["end"]), (11, 12))

    def test_ts_titles_both_quote_styles(self):
        for title, line in (("single quoted", 2), ("double quoted", 3)):
            found, problems = self.resolve(test={"path": "t.test.ts", "name": title})
            self.assertEqual(problems, [])
            self.assertEqual(found["c.test"]["start"], line)
        _, problems = self.resolve(test={"path": "t.test.ts", "name": "nope"})
        self.assertEqual(problems[0].rule, "ANCHOR")

    def js_test(self, path, text, name):
        self.put(path, text)
        return analyze.anchors(
            self.root, "repo", SHA, [{"id": "c", "test": {"path": path, "name": name}}]
        )

    def test_js_and_mjs_titles_resolve(self):
        title = "a friendly name is escaped when it is written as markup"
        text = f"x();\nit('{title}', () => {{}});\n"
        found, problems = self.js_test("t.test.js", text, title)
        self.assertEqual(problems, [])
        self.assertEqual(found["c.test"]["start"], 2)
        self.assertTrue(found["c.test"]["url"].endswith("/t.test.js#L2"))
        found, problems = self.js_test("t.test.mjs", 'test("x", () => {});\n', "x")
        self.assertEqual((problems, found["c.test"]["start"]), ([], 1))

    def test_other_js_suffixes_and_backticks_resolve(self):
        for path in ("a.cjs", "a.jsx", "a.tsx"):
            found, problems = self.js_test(path, "it.only(`tpl`, () => {});\n", "tpl")
            self.assertEqual((problems, found["c.test"]["start"]), ([], 1))

    def test_js_duplicate_title_names_count(self):
        text = "it('twice', () => {});\ntest('twice', () => {});\n"
        found, problems = self.js_test("t.test.js", text, "twice")
        self.assertEqual(found, {})
        self.assertEqual(problems[0].rule, "ANCHOR")
        self.assertIn("2 times", problems[0].message)

    def test_js_comment_and_longer_string_do_not_match(self):
        text = (
            "// it('x', () => {});\n"
            "/*\n"
            " * test('x', () => {});\n"
            " */\n"
            "it('x and more', () => {});\n"
        )
        found, problems = self.js_test("t.test.js", text, "x")
        self.assertEqual(found, {})
        self.assertIn("not found", problems[0].message)

    def test_js_url_before_test_on_same_line_is_not_a_comment(self):
        text = "const u = 'https://example.org/x'; it('x', () => {});\n"
        found, problems = self.js_test("t.test.js", text, "x")
        self.assertEqual((problems, found["c.test"]["start"]), ([], 1))

    def test_js_escaped_quote_then_comment_is_a_comment(self):
        text = "const s = 'a\\'b'; // it('x', () => {});\n"
        found, problems = self.js_test("t.test.js", text, "x")
        self.assertEqual(found, {})
        self.assertIn("not found", problems[0].message)

    def test_unsupported_test_suffix_lists_allowed(self):
        _, problems = self.js_test("t_spec.rb", "it 'x' do\nend\n", "x")
        self.assertEqual(problems[0].rule, "ANCHOR")
        for suffix in (".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"):
            self.assertIn(suffix, problems[0].message)

    def test_bad_path_and_missing_file(self):
        for path in ("../x.py", "missing.py"):
            _, problems = self.resolve(code={"path": path, "anchor": "x"})
            self.assertEqual(problems[0].rule, "ANCHOR")

    def test_non_python_code_anchor_uses_line(self):
        found, _ = self.resolve(code={"path": "t.test.ts", "anchor": "double quoted"})
        self.assertEqual((found["c.code"]["start"], found["c.code"]["end"]), (3, 3))
        self.assertTrue(found["c.code"]["url"].endswith("#L3"))

    def test_paths_exist_rejects_traversal(self):
        self.put("a/b.txt", "x")
        result = analyze.paths_exist(self.root, ["a/b.txt", "a", "nope", "../a/b.txt", "/abs"])
        self.assertEqual(
            result,
            {"a/b.txt": True, "a": True, "nope": False, "../a/b.txt": False, "/abs": False},
        )


class HygieneTest(TreeCase):
    def rules(self):
        return [(f["rule"], f["path"]) for f in analyze.hygiene(self.root)]

    def test_each_rule(self):
        self.put("a.md", "host 10.1.2.3 and 172.20.0.5 and 192.168.1.9\n")
        self.put("b.md", "cg 100.64.0.1\n")
        self.put("c.md", "ll 169.254.10.10\n")
        self.put("d.md", "ula fd12:3456:789a::1\n")
        self.put("e.md", "see nas.lan or printer.local or x.home.arpa or db.internal\n")
        self.put("tool.EXE", "MZ text")
        self.assertEqual(
            self.rules(),
            [
                ("rfc1918", "a.md"),
                ("cgnat", "b.md"),
                ("link_local", "c.md"),
                ("ula", "d.md"),
                ("internal_host", "e.md"),
                ("vendor_binary", "tool.EXE"),
            ],
        )

    def test_ignored_values(self):
        self.put(
            "ok.md",
            "homeassistant.local 192.0.2.5 198.51.100.7 203.0.113.9 2001:db8::1 "
            "172.32.0.1 100.128.0.1 11.1.2.3 1.10.1.2.3 config.local.json 8.8.8.8\n",
        )
        self.assertEqual(self.rules(), [])

    def test_never_includes_matched_text(self):
        self.put("a.md", "secret 10.9.8.7\n")
        self.assertNotIn("10.9.8.7", repr(analyze.hygiene(self.root)))
        self.assertEqual(set(analyze.hygiene(self.root)[0]), {"rule", "path"})

    def test_skips_binary_git_and_large(self):
        self.put("bin.dat", "10.1.2.3\0")
        self.put(".git/config", "10.1.2.3\n")
        self.put("big.txt", "10.1.2.3\n" + "x" * (2 * 1024 * 1024))
        (self.root / "latin.txt").write_bytes(b"10.1.2.3 \xff\n")
        self.assertEqual(self.rules(), [])

    def test_scans_hidden_folders_other_than_git(self):
        self.put(".github/workflows/x.yml", "host: 10.1.2.3\n")
        self.put(".devcontainer/a.json", "db.internal\n")
        self.assertEqual(
            self.rules(),
            [("internal_host", ".devcontainer/a.json"), ("rfc1918", ".github/workflows/x.yml")],
        )

    def test_sorted_unique(self):
        self.put("z.md", "10.1.1.1 10.2.2.2\n")
        self.put("a.md", "10.1.1.1 169.254.1.1\n")
        self.assertEqual(
            self.rules(), [("link_local", "a.md"), ("rfc1918", "a.md"), ("rfc1918", "z.md")]
        )


class LicenseHoldersTest(TreeCase):
    def test_single_line(self):
        self.put("LICENSE", "MIT License\n\nCopyright (c) 2026 Sean Example\n\nPermission\n")
        self.assertEqual(analyze.license_holders(self.root), ["Sean Example"])

    def test_multiple_lines_and_year_range(self):
        self.put(
            "LICENSE.md",
            "Copyright (c) 2019-2024 Upstream Author\nCopyright (C) 2025 Sean Example\n"
            "Copyright (c) 2025 Sean Example\n",
        )
        self.assertEqual(analyze.license_holders(self.root), ["Upstream Author", "Sean Example"])

    def test_none(self):
        self.assertEqual(analyze.license_holders(self.root), [])

    def test_gpl_text_holder_is_dropped(self):
        self.put(
            "LICENSE",
            "GNU GENERAL PUBLIC LICENSE\n Copyright (C) 2007 Free Software Foundation, Inc."
            " <https://fsf.org/>\n",
        )
        self.assertEqual(analyze.license_holders(self.root), [])

    def test_notice_holders_follow_license_holders(self):
        self.put("LICENSE", "Copyright (c) 2026 Sean Example\n")
        self.put("NOTICE.md", "Ported from a library:\n\n    Copyright (c) 2018 Lib Author\n")
        expected = ["Sean Example", "Lib Author"]
        self.assertEqual(analyze.license_holders(self.root), expected)


class HeadingSlugTest(TreeCase):
    def test_en_dash_heading(self):
        self.assertEqual(
            analyze.heading_slugs("## D-1 \u2013 Probe authentication model\n"),
            ["d-1--probe-authentication-model"],
        )

    def test_colon_and_commas_dropped(self):
        text = "## D-12 \u2013 Outbound lookups: NVD today, OSV later\n"
        expected = ["d-12--outbound-lookups-nvd-today-osv-later"]
        self.assertEqual(analyze.heading_slugs(text), expected)

    def test_duplicate_headings_get_numeric_suffixes(self):
        text = "# Notes\n\n## Notes\n\n## Notes\n"
        self.assertEqual(analyze.heading_slugs(text), ["notes", "notes-1", "notes-2"])

    def test_headings_in_fenced_code_are_ignored(self):
        text = "# Real\n\n```sh\n# comment\n## Not a heading\n```\n\n~~~\n# tilde\n~~~\n## After\n"
        self.assertEqual(analyze.heading_slugs(text), ["after", "real"])

    def test_closing_hashes_and_underscores(self):
        self.assertEqual(analyze.heading_slugs("## snake_case Name ##\n"), ["snake_case-name"])

    def test_tab_after_hashes_is_a_heading(self):
        self.assertEqual(analyze.heading_slugs("##\tTabbed Title\t##\n"), ["tabbed-title"])

    def test_not_a_heading_without_space(self):
        self.assertEqual(analyze.heading_slugs("#nope\n"), [])

    def test_headings_for_paths_skips_missing_and_bad_paths(self):
        self.put("docs/a.md", "## One\n")
        result = analyze.headings(self.root, ["docs/a.md", "docs/missing.md", "../x.md"])
        self.assertEqual(result, {"docs/a.md": ["one"]})


if __name__ == "__main__":
    unittest.main()

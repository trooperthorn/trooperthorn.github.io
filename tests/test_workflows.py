"""Rules the GitHub workflows must keep: pinned actions, least privilege, no expressions in scripts.

The workflows are YAML, but these rules are line-shaped, so the test reads lines and needs no
YAML parser. Each rule names the file and line that breaks it.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
EXPECTED = {"ci.yml", "deploy.yml", "refresh.yml"}

USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
PINNED = re.compile(r"^[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+#\s+v\d+(?:\.\d+)*$")
RUN_BLOCK = re.compile(r"^(\s*)(?:-\s+)?run:\s*[|>]-?\s*$")
RUN_INLINE = re.compile(r"^\s*(?:-\s+)?run:\s*(\S.*)$")
JOB_PERMISSIONS = re.compile(r"^    permissions:\s*$")


def lines(name: str) -> list[str]:
    return (WORKFLOWS / name).read_text(encoding="utf-8").splitlines()


def run_script_lines(text: list[str]) -> list[tuple[int, str]]:
    """Every line of shell a workflow runs, with its 1-based line number."""
    found: list[tuple[int, str]] = []
    block_indent: int | None = None
    for number, line in enumerate(text, start=1):
        if block_indent is not None:
            if line.strip() and len(line) - len(line.lstrip()) <= block_indent:
                block_indent = None
            else:
                found.append((number, line))
                continue
        block = RUN_BLOCK.match(line)
        if block:
            block_indent = len(block.group(1))
            continue
        inline = RUN_INLINE.match(line)
        if inline:
            found.append((number, inline.group(1)))
    return found


class WorkflowRulesTest(unittest.TestCase):
    def test_the_three_workflows_exist(self):
        present = {p.name for p in WORKFLOWS.iterdir() if p.suffix in (".yml", ".yaml")}
        self.assertEqual(present, EXPECTED)

    def test_every_action_is_pinned_to_a_commit_with_a_version_comment(self):
        for name in sorted(EXPECTED):
            for number, line in enumerate(lines(name), start=1):
                match = USES.match(line)
                if not match:
                    continue
                with self.subTest(file=name, line=number):
                    self.assertRegex(match.group(1), PINNED)
                    self.assertRegex(match.group(2), VERSION_COMMENT)

    def test_top_level_permissions_are_empty(self):
        for name in sorted(EXPECTED):
            with self.subTest(file=name):
                self.assertIn("permissions: {}", lines(name))

    def test_every_job_states_its_own_permissions(self):
        for name in sorted(EXPECTED):
            text = lines(name)
            jobs = [i for i, line in enumerate(text) if re.match(r"^  [\w-]+:\s*$", line)
                    and text.index("jobs:") < i]
            granted = [i for i, line in enumerate(text) if JOB_PERMISSIONS.match(line)]
            with self.subTest(file=name):
                self.assertEqual(len(jobs), len(granted))

    def test_checkout_never_keeps_the_token(self):
        for name in sorted(EXPECTED):
            text = "\n".join(lines(name))
            with self.subTest(file=name):
                self.assertEqual(text.count("actions/checkout@"),
                                 text.count("persist-credentials: false"))

    def test_no_expression_is_expanded_inside_a_shell_script(self):
        # Values reach scripts through env, so a branch name or title can never become code.
        for name in sorted(EXPECTED):
            for number, line in run_script_lines(lines(name)):
                with self.subTest(file=name, line=number):
                    self.assertNotIn("${{", line)

    def test_only_deploy_can_write_pages_or_attest(self):
        for name in sorted(EXPECTED - {"deploy.yml"}):
            text = "\n".join(lines(name))
            with self.subTest(file=name):
                self.assertNotIn("pages: write", text)
                self.assertNotIn("attestations: write", text)
                self.assertNotIn("id-token: write", text)

    def test_deploy_attests_the_file_the_method_page_tells_readers_to_verify(self):
        text = "\n".join(lines("deploy.yml"))
        self.assertIn("subject-path: dist/SHA256SUMS", text)
        policy = (ROOT / "tools" / "sitelib" / "render_policy.py").read_text(encoding="utf-8")
        self.assertIn("/.github/workflows/deploy.yml", policy)

    def test_release_gates_run_strict_before_deploy_and_refresh(self):
        for name in ("deploy.yml", "refresh.yml"):
            text = "\n".join(lines(name))
            with self.subTest(file=name):
                self.assertIn("python tools/check.py --pre --strict", text)
                self.assertIn("python tools/check.py --post --strict", text)

    def test_refresh_never_deploys_or_merges(self):
        text = "\n".join(lines("refresh.yml"))
        for word in ("deploy-pages", "gh pr merge", "git push origin main", "--force"):
            with self.subTest(word=word):
                self.assertNotIn(word, text)

    def test_the_run_scanner_sees_block_and_inline_scripts(self):
        sample = ["      - run: echo one", "      - name: x", "        run: |",
                  "          echo two", "          echo three", "      - name: y"]
        self.assertEqual([n for n, _ in run_script_lines(sample)], [1, 4, 5])


class DependencyPinsTest(unittest.TestCase):
    def test_dependabot_watches_actions_and_the_lint_pin(self):
        text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn("package-ecosystem: github-actions", text)
        self.assertIn("package-ecosystem: pip", text)

    def test_ruff_is_pinned_by_version_and_hash(self):
        text = (ROOT / ".github" / "ruff-requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^ruff==\d+\.\d+\.\d+ \\$")
        self.assertRegex(text, r"--hash=sha256:[0-9a-f]{64}")


if __name__ == "__main__":
    unittest.main()

"""Collector tests: fake fetch, a fake clone that builds git repositories, no network."""

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import collect
from sitelib import gitfacts

from tests.test_gitfacts import git, init
from tests.test_github import API, FakeFetch, routes

HERE = Path(__file__).resolve().parent
TREES = HERE / "fixtures" / "repos"
SITE = HERE / "fixtures" / "site_basic"
AUTHORS = HERE.parent / "tools" / "authors.toml"
FIXED_NOW = "2026-12-06T18:00:00Z"
PARENT_URL = "https://github.com/upstreamdev/demo_fork.git"
TOKEN = "ghp_faketokenvalue1234567890"


def commit_tree(repo: Path, tree: Path, who: str, date: str, message: str = "import") -> None:
    shutil.copytree(tree, repo, dirs_exist_ok=True)
    git(repo, "add", "-A", who=who)
    env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    identity = ["-c", f"user.name={who}", "-c", "user.email=who@example.invalid"]
    subprocess.run(
        ["git", *identity, "commit", "-q", "-m", message],
        cwd=repo, env=env, check=True, capture_output=True,
    )


class FakeClone:
    """Builds a temporary git repository from tests/fixtures/repos/<name> instead of cloning."""

    def __init__(self, scratch: Path, fail: set[str] | None = None) -> None:
        self.scratch = scratch
        self.fail = fail or set()
        self.calls: list[tuple[str, bool]] = []
        self.parent = init(scratch / "parent")
        tree = TREES / "upstream_demo_fork"
        commit_tree(self.parent, tree, "Upstream Dev", "2023-01-02T10:00:00")

    def __call__(self, url: str, dest: Path, full: bool = False) -> None:
        name = url.rsplit("/", 1)[-1].removesuffix(".git")
        self.calls.append((name, full))
        if name in self.fail:
            raise subprocess.CalledProcessError(128, ["git", "clone"], stderr="fatal")
        if name == "ha_int_demo_fork":
            git(self.scratch, "clone", "-q", self.parent.as_posix(), Path(dest).as_posix())
            commit_tree(Path(dest), TREES / name, "trooperthorn", "2024-03-05T12:00:00")
        else:
            init(Path(dest))
            commit_tree(Path(dest), TREES / name, "trooperthorn", "2024-03-05T12:00:00")

    def fork_facts(self, repo: Path, parent_url: str, branch: str) -> dict:
        assert parent_url == PARENT_URL
        return gitfacts.fork_facts(repo, self.parent.as_uri(), branch)


class CollectCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "site"
        shutil.copytree(SITE / "content", self.root / "content")
        (self.root / "tools").mkdir()
        shutil.copyfile(AUTHORS, self.root / "tools" / "authors.toml")
        self.out = self.root / "data" / "facts.json"

    def deps(self, fail: set[str] | None = None, fetch=None):
        self.cloner = FakeClone(self.tmp / f"scratch{len(list(self.tmp.iterdir()))}", fail)
        return collect.Deps(
            fetch=fetch or self.fetch(),
            clone=self.cloner,
            fork_facts=self.cloner.fork_facts,
            now=lambda: FIXED_NOW,
        )

    def fetch(self) -> FakeFetch:
        table = routes()
        digest = "sha256:" + "1" * 64
        other = "sha256:" + "4" * 64
        table[f"{API}/repos/trooperthorn/ha_int_demo_fork/releases/latest"] = (
            200, "release_plain.json", {})
        table[f"{API}/repos/trooperthorn/ha_int_demo_fork/attestations/{other}"] = (
            404, "not_found.json", {})
        table[f"{API}/repos/trooperthorn/ha_int_demo/attestations/{digest}"] = (
            200, "attestation_ok.json", {})
        return FakeFetch(table)

    def run_main(self, *args: str, deps=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = ["--root", str(self.root), *args]
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = collect.main(argv, deps or self.deps())
        return code, stdout.getvalue(), stderr.getvalue()

    def facts(self) -> dict:
        return json.loads(self.out.read_text(encoding="utf-8"))


class CollectOutputTest(CollectCase):
    def test_writes_facts_matching_the_schema(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        facts = self.facts()
        self.assertEqual(
            sorted(facts),
            ["aggregates", "collected_at", "owner", "public_repos", "repos", "schema"],
        )
        self.assertEqual(facts["schema"], 1)
        self.assertEqual(facts["owner"], "trooperthorn")
        self.assertEqual(facts["collected_at"], FIXED_NOW)
        self.assertEqual(
            facts["public_repos"], ["ha_int_demo", "ha_int_demo_fork", "ha_int_scratch"]
        )
        self.assertEqual(sorted(facts["repos"]), ["ha_int_demo", "ha_int_demo_fork"])

    def test_original_repo_facts(self):
        self.run_main()
        demo = self.facts()["repos"]["ha_int_demo"]
        self.assertEqual(len(demo["sha"]), 40)
        self.assertEqual(demo["default_branch"], "main")
        self.assertEqual(demo["html_url"], "https://github.com/trooperthorn/ha_int_demo")
        self.assertEqual(demo["first_commit_date"], "2024-03-05")
        self.assertIsNone(demo["fork"])
        self.assertEqual(demo["manifest"]["domain"], "demo")
        self.assertEqual(
            demo["tests"],
            {"method": "python-ast", "files": 1, "functions": 2, "fork_added_functions": None},
        )
        self.assertEqual(demo["workflows"], ["ci.yml"])
        self.assertTrue(demo["controls"]["actions_sha_pinned"])
        self.assertTrue(demo["controls"]["dependabot"])
        self.assertEqual(demo["license_holders"], ["Pat Example"])
        self.assertEqual(demo["probes"], {"ws_owner": 2})
        self.assertEqual(sorted(demo["anchors"]), ["ws-gating.code", "ws-gating.test"])
        self.assertTrue(demo["anchors"]["ws-gating.code"]["url"].startswith(
            f"https://github.com/trooperthorn/ha_int_demo/blob/{demo['sha']}/"))
        self.assertEqual(
            demo["headings"], {"docs/decisions/001-serial.md": ["context", "why-serial"]}
        )
        self.assertEqual(demo["commits"]["owner"], 1)
        self.assertEqual(demo["commits"]["total"], 1)
        self.assertEqual(demo["hygiene"], [{"rule": "rfc1918", "path": "docs/notes.md"}])
        self.assertEqual(
            demo["paths"],
            {
                "Screenshots/main-ui.png": True,
                "custom_components/demo/ws.py": True,
                "docs/decisions/001-serial.md": True,
                "docs/security.md": True,
                "hacs.json": False,
                "tests/test_ws.py": True,
            },
        )

    def test_release_facts(self):
        self.run_main()
        facts = self.facts()["repos"]
        release = facts["ha_int_demo"]["release"]
        self.assertEqual(release["tag"], "v1.0.0")
        self.assertTrue(release["immutable"])
        self.assertTrue(release["has_sbom"])
        self.assertTrue(release["has_sha256sums"])
        self.assertTrue(release["attested"])
        self.assertEqual(
            [a["name"] for a in release["assets"]], ["SHA256SUMS", "demo.spdx.json", "demo.zip"]
        )
        self.assertTrue(release["assets"][0]["digest"].startswith("sha256:"))
        plain = facts["ha_int_demo_fork"]["release"]
        self.assertFalse(plain["has_sbom"])
        self.assertFalse(plain["has_sha256sums"])
        self.assertFalse(plain["attested"])
        self.assertNotIn("immutable", plain)

    def test_missing_release_is_null(self):
        deps = self.deps()
        del_key = f"{API}/repos/trooperthorn/ha_int_demo/releases/latest"
        deps.fetch.routes.pop(del_key)
        self.run_main(deps=deps)
        self.assertIsNone(self.facts()["repos"]["ha_int_demo"]["release"])

    def test_fork_facts_and_full_clone(self):
        deps = self.deps()
        self.run_main(deps=deps)
        fork = self.facts()["repos"]["ha_int_demo_fork"]
        self.assertEqual(
            sorted(deps.clone.calls), [("ha_int_demo", False), ("ha_int_demo_fork", True)]
        )
        self.assertEqual(fork["fork"]["parent"], "upstreamdev/demo_fork")
        self.assertEqual(fork["fork"]["parent_branch"], "main")
        self.assertEqual((fork["fork"]["ahead"], fork["fork"]["behind"]), (1, 0))
        self.assertTrue(fork["fork"]["diff_complete"])
        self.assertNotIn("fork_added_functions", fork["fork"])
        self.assertEqual(fork["tests"]["fork_added_functions"], 2)
        self.assertEqual(fork["tests"]["functions"], 3)
        self.assertEqual(fork["commits"]["upstream"], 1)
        self.assertEqual(fork["commits"]["owner"], 1)

    def test_images_hashed_and_copied(self):
        self.run_main()
        source = TREES / "ha_int_demo" / "Screenshots" / "main-ui.png"
        expected = hashlib.sha256(source.read_bytes()).hexdigest()
        demo = self.facts()["repos"]["ha_int_demo"]
        self.assertEqual(demo["images"], {"Screenshots/main-ui.png": expected})
        copied = self.root / "data" / "images" / "ha_int_demo" / "Screenshots" / "main-ui.png"
        self.assertEqual(copied.read_bytes(), source.read_bytes())

    def test_aggregates(self):
        self.run_main()
        agg = self.facts()["aggregates"]
        self.assertEqual(
            agg,
            {
                "actions_sha_pinned": 1,
                "attestation": 0,
                "bandit": 0,
                "codeql": 0,
                "dependabot": 1,
                "featured_test_functions": 2,
                "grype_gate": 0,
                "public_repos": 3,
                "sbom": 0,
                "security_md": 1,
                "shown_repos": 2,
                "with_workflows": 1,
            },
        )

    def test_file_format_and_determinism(self):
        self.run_main()
        first = self.out.read_bytes()
        self.assertTrue(first.endswith(b"}\n"))
        self.assertNotIn(b"\r", first)
        self.assertIn(b'\n  "aggregates": {', first)
        self.out.unlink()
        self.run_main()
        self.assertEqual(self.out.read_bytes(), first)

    def test_no_token_in_output_or_facts(self):
        failure = urllib.error.URLError(f"unreachable {TOKEN}")
        deps = collect.Deps(clone=self.deps().clone)
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": TOKEN}):
            with mock.patch("sitelib.github.urllib.request.urlopen", side_effect=failure):
                code, out, err = self.run_main(deps=deps)
        self.assertEqual(code, 1)
        self.assertNotIn(TOKEN, out + err)
        self.assertFalse(self.out.exists())
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": TOKEN}):
            code, out, err = self.run_main()
        self.assertEqual(code, 0)
        self.assertNotIn(TOKEN, out + err)
        self.assertNotIn(TOKEN, self.out.read_text(encoding="utf-8"))


class CollectModesTest(CollectCase):
    def test_only_merges_into_existing_facts(self):
        self.run_main()
        facts = self.facts()
        facts["repos"]["ha_int_demo"]["marker"] = "keep"
        facts["repos"]["ha_int_demo_fork"]["marker"] = "replace"
        facts["collected_at"] = "2020-01-01T00:00:00Z"
        self.out.write_text(json.dumps(facts), encoding="utf-8")
        deps = self.deps()
        code, _, err = self.run_main("--only", "ha_int_demo_fork", deps=deps)
        self.assertEqual(code, 0, err)
        merged = self.facts()
        self.assertEqual(merged["repos"]["ha_int_demo"]["marker"], "keep")
        self.assertNotIn("marker", merged["repos"]["ha_int_demo_fork"])
        self.assertEqual(merged["collected_at"], FIXED_NOW)
        self.assertEqual([c[0] for c in deps.clone.calls], ["ha_int_demo_fork"])
        self.assertEqual(merged["aggregates"]["shown_repos"], 2)

    def test_only_without_existing_file_and_unknown_repo(self):
        code, _, err = self.run_main("--only", "ha_int_demo")
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(self.facts()["repos"]), ["ha_int_demo"])
        code, _, err = self.run_main("--only", "ha_int_scratch")
        self.assertEqual(code, 1)
        self.assertIn("not a shown repository", err)

    def test_hygiene_prints_findings_and_writes_nothing(self):
        code, out, _ = self.run_main("--hygiene")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "ha_int_demo rfc1918 docs/notes.md")
        self.assertFalse(self.out.exists())
        self.assertFalse((self.root / "data" / "images").exists())

    def test_out_sets_path(self):
        target = self.tmp / "elsewhere" / "facts.json"
        code, _, err = self.run_main("--out", str(target))
        self.assertEqual(code, 0, err)
        self.assertTrue(target.is_file())
        self.assertFalse(self.out.exists())

    def test_failing_repo_exits_nonzero_and_keeps_previous_facts(self):
        self.run_main()
        before = self.out.read_bytes()
        images_before = (self.root / "data" / "images" / "ha_int_demo" / "Screenshots"
                         / "main-ui.png").read_bytes()
        code, _, err = self.run_main(deps=self.deps(fail={"ha_int_demo_fork"}))
        self.assertEqual(code, 1)
        self.assertIn("failed ha_int_demo_fork", err)
        self.assertEqual(self.out.read_bytes(), before)
        self.assertEqual(
            (self.root / "data" / "images" / "ha_int_demo" / "Screenshots"
             / "main-ui.png").read_bytes(),
            images_before,
        )
        self.assertEqual(list(self.out.parent.glob("*.tmp")), [])

    def test_failing_repo_without_previous_facts_writes_nothing(self):
        code, _, _ = self.run_main(deps=self.deps(fail={"ha_int_demo"}))
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())

    def test_api_failure_for_repo_is_reported(self):
        deps = self.deps()
        deps.fetch.routes.pop(f"{API}/repos/trooperthorn/ha_int_demo")
        code, _, err = self.run_main(deps=deps)
        self.assertEqual(code, 1)
        self.assertIn("failed ha_int_demo:", err)
        self.assertFalse(self.out.exists())

    def test_shown_repo_not_public_fails(self):
        deps = self.deps()
        page = deps.fetch.routes[f"{API}/users/trooperthorn/repos?type=owner&per_page=100"]
        deps.fetch.routes[f"{API}/users/trooperthorn/repos?type=owner&per_page=100"] = (
            200, [], page[2])
        deps.fetch.routes[f"{API}/users/trooperthorn/repos?type=owner&per_page=100&page=2"] = (
            200, [], {})
        code, _, err = self.run_main(deps=deps)
        self.assertEqual(code, 1)
        self.assertIn("not a public repository", err)

    def test_invalid_content_fails_before_network(self):
        (self.root / "content" / "excluded.toml").write_text("bogus = 1\n", encoding="utf-8")
        deps = self.deps()
        code, _, err = self.run_main(deps=deps)
        self.assertEqual(code, 1)
        self.assertIn("SCHEMA", err)
        self.assertEqual(deps.fetch.calls, [])

    def test_probe_problem_is_reported_but_facts_are_written(self):
        path = self.root / "content" / "projects" / "demo-panel.toml"
        text = path.read_text(encoding="utf-8").replace("ws.py\"\nmethod", "gone.py\"\nmethod")
        path.write_text(text, encoding="utf-8", newline="\n")
        code, _, err = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("warning PROBE", err)
        self.assertEqual(self.facts()["repos"]["ha_int_demo"]["probes"], {})


if __name__ == "__main__":
    unittest.main()

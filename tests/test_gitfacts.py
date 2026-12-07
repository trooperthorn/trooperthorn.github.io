"""Git analysis tests: upstream and fork repositories are built with git init."""

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sitelib import gitfacts

MODEL = "Clau" + "de"  # assembled so the source holds no literal model name
AUTHORS = Path(__file__).resolve().parent.parent / "tools" / "authors.toml"


def git(cwd: Path, *args: str, who: str = "Fixture Person") -> str:
    identity = ["-c", f"user.name={who}", "-c", "user.email=who@example.invalid"]
    result = subprocess.run(
        ["git", *identity, *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout


def init(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "uploadpack.allowFilter", "true")
    git(path, "config", "uploadpack.allowAnySHA1InWant", "true")
    return path


def commit(repo: Path, rel: str, text: str, who: str = "Fixture Person",
           message: str = "change", date: str = "2024-03-05T12:00:00") -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", "-A", who=who)
    env_args = ["commit", "-q", "-m", message]
    previous = {k: os.environ.get(k) for k in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE")}
    os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = date
    try:
        git(repo, *env_args, who=who)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class RepoCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class ForkCase(RepoCase):
    def setUp(self):
        super().setUp()
        self.upstream = init(self.tmp / "upstream")
        commit(self.upstream, "tests/test_a.py", "def test_a(): pass\n",
               date="2023-01-02T10:00:00")
        commit(self.upstream, "README.md", "hello\n", who="Upstream Dev")
        self.base = git(self.upstream, "rev-parse", "HEAD").strip()
        self.fork = self.tmp / "fork"
        git(self.tmp, "clone", "-q", self.upstream.as_posix(), self.fork.as_posix())
        commit(self.fork, "tests/test_b.py", "def test_b(): pass\ndef test_c(): pass\n",
               who="Sean")
        commit(self.fork, "README.md", "hello\nmore\n", who="Sean")
        commit(self.upstream, "extra.txt", "x\n", who="Upstream Dev")
        self.url = self.upstream.as_uri()


class CloneTest(ForkCase):
    def test_blobless_clone_head_and_first_date(self):
        dest = self.tmp / "clone"
        gitfacts.clone(self.upstream.as_uri(), dest)
        flt = git(dest, "config", "remote.origin.partialclonefilter").strip()
        self.assertEqual(flt, "blob:none")
        self.assertTrue((dest / "README.md").exists())
        self.assertEqual(gitfacts.head_sha(dest), git(self.upstream, "rev-parse", "HEAD").strip())
        self.assertEqual(gitfacts.first_commit_date(dest), "2023-01-02")

    def test_full_clone_has_no_filter(self):
        dest = self.tmp / "full"
        gitfacts.clone(self.upstream.as_uri(), dest, full=True)
        with self.assertRaises(subprocess.CalledProcessError):
            git(dest, "config", "remote.origin.partialclonefilter")

    def test_first_commit_date_takes_earliest_root(self):
        repo = init(self.tmp / "roots")
        commit(repo, "a.txt", "a\n", date="2022-06-01T00:00:00")
        git(repo, "checkout", "-q", "--orphan", "other")
        commit(repo, "b.txt", "b\n", date="2020-02-03T00:00:00")
        git(repo, "checkout", "-q", "main")
        git(repo, "merge", "-q", "--allow-unrelated-histories", "-m", "join", "other")
        self.assertEqual(gitfacts.first_commit_date(repo), "2020-02-03")


class ForkFactsTest(ForkCase):
    def test_fork_comparison(self):
        dest = self.tmp / "forkclone"
        gitfacts.clone(self.fork.as_uri(), dest)
        facts = gitfacts.fork_facts(dest, self.url, "main")
        self.assertEqual(facts["merge_base"], self.base)
        self.assertEqual((facts["ahead"], facts["behind"]), (2, 1))
        self.assertEqual(facts["shortstat"], {"files": 2, "insertions": 3, "deletions": 0})
        self.assertTrue(facts["diff_complete"])
        self.assertEqual(facts["fork_added_functions"], 2)

    def test_test_count_at_revisions(self):
        dest = self.tmp / "forkclone"
        gitfacts.clone(self.fork.as_uri(), dest)
        gitfacts.fork_facts(dest, self.url, "main")
        self.assertEqual(gitfacts.test_count_at(dest, self.base), 1)
        self.assertEqual(gitfacts.test_count_at(dest, "HEAD"), 3)

    def test_parse_shortstat_variants(self):
        self.assertEqual(
            gitfacts.parse_shortstat(""), {"files": 0, "insertions": 0, "deletions": 0}
        )
        self.assertEqual(
            gitfacts.parse_shortstat(" 1 file changed, 4 deletions(-)\n"),
            {"files": 1, "insertions": 0, "deletions": 4},
        )


class AuthorshipTest(RepoCase):
    def test_every_class_is_counted_without_names(self):
        repo = init(self.tmp / "repo")
        commit(repo, "a", "1\n", who="Zed Upstream")
        base = git(repo, "rev-parse", "HEAD").strip()
        commit(repo, "a", "2\n", who="Sean")
        commit(repo, "a", "3\n", who="Sean",
               message="work\n\nCo-authored-by: " + MODEL + " Helper <noreply@example.invalid>")
        commit(repo, "a", "4\n", who="Sean",
               message="work\n\nCo-authored-by: Pat Human <pat@example.invalid>")
        commit(repo, "a", "5\n", who=MODEL + " Code")
        commit(repo, "a", "6\n", who="dependabot[bot]")
        commit(repo, "a", "7\n", who="Robert Stranger")
        counts = gitfacts.authorship(repo, AUTHORS, merge_base=base)
        self.assertEqual(
            counts,
            {"total": 7, "owner": 3, "agent_authored": 1, "agent_coauthored": 1,
             "bot": 1, "upstream": 1, "other": 1},
        )
        text = repr(counts)
        for name in ("Zed", "Sean", MODEL, "Robert", "dependabot"):
            self.assertNotIn(name, text)

    def test_without_merge_base_nothing_is_upstream(self):
        repo = init(self.tmp / "repo")
        commit(repo, "a", "1\n", who="Zed Upstream")
        counts = gitfacts.authorship(repo, AUTHORS)
        self.assertEqual((counts["upstream"], counts["other"], counts["total"]), (0, 1, 1))


class RemoveCloneTest(RepoCase):
    def test_removes_tree_with_read_only_files(self):
        root = self.tmp / "clone"
        nested = root / ".git" / "objects" / "pack"
        nested.mkdir(parents=True)
        pack = nested / "pack-1.idx"
        pack.write_text("x", encoding="utf-8")
        os.chmod(pack, stat.S_IREAD)
        gitfacts.remove_clone(root)
        self.assertFalse(root.exists())

    def test_missing_path_is_fine(self):
        gitfacts.remove_clone(self.tmp / "nothing")


class ArgumentListTest(ForkCase):
    def test_all_git_calls_are_argument_lists(self):
        real = subprocess.run
        calls = []

        def spy(cmd, *args, **kwargs):
            calls.append((cmd, kwargs))
            return real(cmd, *args, **kwargs)

        dest = self.tmp / "spy"
        with mock.patch("sitelib.gitfacts.subprocess.run", spy):
            gitfacts.clone(self.fork.as_uri(), dest)
            gitfacts.fork_facts(dest, self.url, "main")
            gitfacts.authorship(dest, AUTHORS)
            gitfacts.head_sha(dest)
            gitfacts.first_commit_date(dest)
        self.assertTrue(calls)
        for cmd, kwargs in calls:
            self.assertIsInstance(cmd, list)
            self.assertEqual(cmd[0], "git")
            self.assertTrue(kwargs.get("check"))
            self.assertFalse(kwargs.get("shell", False))
            self.assertEqual(kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")


if __name__ == "__main__":
    unittest.main()

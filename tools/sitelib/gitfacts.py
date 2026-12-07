"""Git analysis for the facts collector: clone, fork comparison and authorship.

Every git call goes through run_git with an argument list. Nothing here returns
author names or emails; authorship returns counts only.
"""

import fnmatch
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from sitelib import analyze

PARENT_REMOTE = "parent"
SHORTSTAT_PART = re.compile(r"(\d+) (file|insertion|deletion)")
COAUTHOR_LINE = re.compile(r"^co-authored-by:\s*(.*?)\s*(?:<[^>]*>)?\s*$", re.IGNORECASE)
FIELD_SEP = "\x1f"
RECORD_SEP = "\x1e"


def run_git(args: list[str], cwd: Path | str | None = None) -> str:
    """Run git with an argument list; raise CalledProcessError on failure; return stdout."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.stdout


def clone(url: str, dest: Path | str, full: bool = False) -> None:
    """Clone url into dest (blobless unless full), then check out the default branch."""
    args = ["clone", "--no-checkout"]
    if not full:
        args.append("--filter=blob:none")
    run_git([*args, url, str(dest)])
    branch = run_git(["symbolic-ref", "--short", "HEAD"], cwd=dest).strip()
    run_git(["checkout", branch], cwd=dest)


def head_sha(repo: Path | str) -> str:
    """Return the full SHA of HEAD."""
    return run_git(["rev-parse", "HEAD"], cwd=repo).strip()


def first_commit_date(repo: Path | str) -> str:
    """Return YYYY-MM-DD of the earliest root commit reachable from HEAD."""
    out = run_git(
        ["log", "--max-parents=0", "--date=short", "--format=%ad", "HEAD"], cwd=repo
    )
    return min(line for line in out.splitlines() if line.strip())


def parse_shortstat(text: str) -> dict[str, int]:
    """Parse 'git diff --shortstat' output into {files, insertions, deletions}."""
    stat_counts = {"files": 0, "insertions": 0, "deletions": 0}
    for number, kind in SHORTSTAT_PART.findall(text):
        stat_counts[kind + "s"] = int(number)
    return stat_counts


def test_count_at(repo: Path | str, rev: str) -> int:
    """Count test functions in the tree at rev, materialised with git archive."""
    with tempfile.TemporaryDirectory() as tmp:
        tar_path = Path(tmp) / "tree.tar"
        out_dir = Path(tmp) / "tree"
        out_dir.mkdir()
        run_git(["archive", "--format=tar", "-o", str(tar_path), rev], cwd=repo)
        with tarfile.open(tar_path) as archive:
            archive.extractall(out_dir, filter="data")
        return int(analyze.count_tests(out_dir)["functions"] or 0)



def fork_facts(
    repo: Path | str, parent_url: str, parent_branch: str
) -> dict[str, Any]:
    """Compare the clone's HEAD with the parent branch; no API file cap applies."""
    ref = f"refs/remotes/{PARENT_REMOTE}/{parent_branch}"
    run_git(["remote", "add", PARENT_REMOTE, parent_url], cwd=repo)
    run_git(
        ["fetch", "--no-tags", "--filter=blob:none", PARENT_REMOTE,
         f"+refs/heads/{parent_branch}:{ref}"],
        cwd=repo,
    )
    base = run_git(["merge-base", "HEAD", ref], cwd=repo).strip()
    counts = run_git(["rev-list", "--left-right", "--count", f"HEAD...{ref}"], cwd=repo)
    ahead, behind = (int(part) for part in counts.split())
    shortstat = parse_shortstat(run_git(["diff", "--shortstat", f"{base}..HEAD"], cwd=repo))
    added = test_count_at(repo, "HEAD") - test_count_at(repo, base)
    return {
        "merge_base": base,
        "ahead": ahead,
        "behind": behind,
        "shortstat": shortstat,
        "diff_complete": True,
        "fork_added_functions": added,
    }


def _patterns(table: dict[str, Any], key: str) -> list[str]:
    values = table.get(key, [])
    return [v for v in values if isinstance(v, str)]


def _matches(name: str, patterns: list[str]) -> bool:
    # '[' is literal in authors.toml (so "*[bot]" means a name ending in "[bot]").
    return any(fnmatch.fnmatchcase(name, p.replace("[", "[[]")) for p in patterns)


def _coauthor_names(message: str) -> list[str]:
    names = []
    for line in message.splitlines():
        found = COAUTHOR_LINE.match(line.strip())
        if found:
            names.append(found.group(1))
    return names


def _commits(repo: Path | str) -> list[tuple[str, str, str]]:
    out = run_git(
        ["log", f"--format=%H{FIELD_SEP}%an{FIELD_SEP}%B{RECORD_SEP}", "HEAD"], cwd=repo
    )
    commits = []
    for record in out.split(RECORD_SEP):
        if record.strip():
            sha, name, message = record.strip("\n").split(FIELD_SEP, 2)
            commits.append((sha, name, message))
    return commits


def authorship(
    repo: Path | str, authors_toml_path: Path | str, merge_base: str | None = None
) -> dict[str, int]:
    """Return counts: total, owner, agent_authored, agent_coauthored, bot, upstream, other."""
    config = tomllib.loads(Path(authors_toml_path).read_text(encoding="utf-8"))
    classes = config.get("classes", {})
    owner = _patterns(classes, "owner")
    agent = _patterns(classes, "agent")
    bot = _patterns(classes, "bot")
    coauthor_agent = _patterns(config.get("coauthor", {}), "agent")
    upstream: set[str] = set()
    if merge_base:
        upstream = set(run_git(["rev-list", merge_base], cwd=repo).split())
    counts = dict.fromkeys(
        ("total", "owner", "agent_authored", "agent_coauthored", "bot", "upstream", "other"), 0
    )
    for sha, name, message in _commits(repo):
        counts["total"] += 1
        if sha in upstream:
            counts["upstream"] += 1
        elif _matches(name, owner):
            counts["owner"] += 1
            if any(_matches(n, coauthor_agent) for n in _coauthor_names(message)):
                counts["agent_coauthored"] += 1
        elif _matches(name, agent):
            counts["agent_authored"] += 1
        elif _matches(name, bot):
            counts["bot"] += 1
        else:
            counts["other"] += 1
    return counts


def remove_clone(path: Path | str) -> None:
    """Delete a temporary clone, including read-only pack files on Windows."""
    root = Path(path)
    if not root.exists():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        for name in [*dirnames, *filenames]:
            item = os.path.join(dirpath, name)
            if not os.path.islink(item):
                os.chmod(item, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
    shutil.rmtree(root)

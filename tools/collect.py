"""Collect facts from the public GitHub repositories into data/facts.json.

This is the only stage that touches the network. Usage:
    python tools/collect.py [--out data/facts.json] [--hygiene] [--only <repo>...]
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sitelib import analyze, content, gitfacts, github
from sitelib.problems import Problem, format_problem

SCHEMA = 1
MAX_IMAGE_BYTES = 5 * 1024 * 1024
AGG_CONTROLS = ("codeql", "dependabot", "bandit", "grype_gate", "attestation", "sbom",
                "security_md", "actions_sha_pinned")  # fmt: skip
EXPECTED_ERRORS = (github.GitHubError, subprocess.CalledProcessError, OSError, ValueError)

CloneFn = Callable[..., None]
ForkFn = Callable[[Path, str, str], dict[str, Any]]


class Deps:
    """Injectable collaborators: GitHub fetch, git clone, fork comparison and the clock."""

    def __init__(
        self,
        fetch: github.Fetch | None = None,
        clone: CloneFn | None = None,
        fork_facts: ForkFn | None = None,
        now: Callable[[], str] | None = None,
    ) -> None:
        self.fetch = fetch
        self.clone = clone or gitfacts.clone
        self.fork_facts = fork_facts or gitfacts.fork_facts
        self.now = now or _utc_now


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def shown_repos(projects: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group project tables by repository name, sorted by repository name."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for slug in sorted(projects):
        grouped.setdefault(str(projects[slug]["repo"]), []).append(projects[slug])
    return dict(sorted(grouped.items()))


HACS_PATH = "hacs.json"
HACS_KINDS = ("integration", "card")


def referenced_paths(projects: list[dict[str, Any]]) -> list[str]:
    """Every repository path the content references for these projects, sorted and unique."""
    found: set[str] = set()
    for project in projects:
        if project.get("kind") in HACS_KINDS:
            found.add(HACS_PATH)
        for key in ("docs", "decisions", "image"):
            found.update(str(item["path"]) for item in project.get(key, []))
        found.update(str(p) for p in project.get("promote", {}).get("when_paths", []))
        for claim in project.get("claim", []):
            for kind in ("code", "test"):
                if kind in claim:
                    found.add(str(claim[kind]["path"]))
    return sorted(found)


def anchored_decision_paths(projects: list[dict[str, Any]]) -> list[str]:
    """Paths of decision records that a project links with an anchor."""
    entries = [d for project in projects for d in project.get("decisions", [])]
    return [str(d["path"]) for d in entries if d.get("anchor")]


def _release_facts(client: github.Client, repo: str, release: dict[str, Any]) -> dict[str, Any]:
    assets = sorted(
        ({"name": str(a["name"]), "digest": a.get("digest")} for a in release.get("assets", [])),
        key=lambda a: a["name"],
    )
    names = [a["name"] for a in assets]
    # SHA256SUMS first: it covers the other assets, so it is the likeliest to be attested.
    order = sorted((a for a in assets if a["digest"]), key=lambda a: a["name"] != "SHA256SUMS")
    attested = any(client.attested(repo, str(a["digest"])) for a in order)
    facts: dict[str, Any] = {
        "tag": release.get("tag_name"),
        "published_at": release.get("published_at"),
        "assets": assets,
        "has_sbom": any(n.endswith(".spdx.json") for n in names),
        "has_sha256sums": "SHA256SUMS" in names,
        "attested": attested,
    }
    if "immutable" in release:
        facts["immutable"] = release["immutable"]
    return facts


def _read_images(
    root: Path, projects: list[dict[str, Any]]
) -> tuple[dict[str, str], dict[str, bytes]]:
    hashes: dict[str, str] = {}
    blobs: dict[str, bytes] = {}
    base = root.resolve()
    for project in projects:
        for image in project.get("image", []):
            rel = str(image["path"])
            target = (root / rel).resolve()
            if content.path_error(rel) or not target.is_relative_to(base) or not target.is_file():
                continue
            if target.stat().st_size > MAX_IMAGE_BYTES:
                raise ValueError(f"image {rel} is larger than {MAX_IMAGE_BYTES} bytes")
            data = target.read_bytes()
            hashes[rel] = hashlib.sha256(data).hexdigest()
            blobs[rel] = data
    return hashes, blobs


def _fork_block(meta: dict[str, Any], root: Path, deps: Deps) -> tuple[dict[str, Any], int]:
    parent = meta.get("parent")
    if not isinstance(parent, dict) or not parent.get("full_name"):
        raise ValueError("fork has no parent in the repository metadata")
    branch = str(parent.get("default_branch") or "main")
    url = f"https://github.com/{parent['full_name']}.git"
    result = dict(deps.fork_facts(root, url, branch))
    added = int(result.pop("fork_added_functions"))
    block = {"parent": str(parent["full_name"]), "parent_branch": branch, **result}
    return block, added


def collect_repo(
    client: github.Client,
    deps: Deps,
    repo: str,
    projects: list[dict[str, Any]],
    authors: Path,
) -> tuple[dict[str, Any], dict[str, bytes], list[Problem]]:
    """Gather the facts for one repository. Returns (facts, image bytes, probe/anchor problems)."""
    meta = client.repo(repo)
    is_fork = bool(meta.get("fork"))
    release = client.latest_release(repo)
    tmp = Path(tempfile.mkdtemp(prefix="collect-"))
    try:
        root = tmp / "clone"
        deps.clone(f"https://github.com/{client.owner}/{repo}.git", root, full=is_fork)
        sha = gitfacts.head_sha(root)
        fork, added = _fork_block(meta, root, deps) if is_fork else (None, None)
        tests = analyze.count_tests(root)
        probe_list = [p for project in projects for p in project.get("probe", [])]
        claims = [c for project in projects for c in project.get("claim", [])]
        probe_values, problems = analyze.probes(root, probe_list)
        anchor_values, anchor_problems = analyze.anchors(root, repo, sha, claims)
        image_hashes, blobs = _read_images(root, projects)
        facts = {
            "sha": sha,
            "default_branch": meta.get("default_branch"),
            "html_url": meta.get("html_url"),
            "created_at": meta.get("created_at"),
            "pushed_at": meta.get("pushed_at"),
            "first_commit_date": gitfacts.first_commit_date(root),
            "fork": fork,
            "manifest": analyze.manifest(root),
            "app_configs": analyze.app_configs(root),
            "tests": {
                "method": tests["method"],
                "files": tests["files"],
                "functions": tests["functions"],
                "fork_added_functions": added,
            },
            "quality": analyze.quality(root),
            "coverage_gate": analyze.coverage_gate(root),
            "workflows": analyze.workflows(root),
            "controls": analyze.controls(root),
            "release": _release_facts(client, repo, release) if release else None,
            "license_holders": analyze.license_holders(root),
            "commits": gitfacts.authorship(
                root, authors, fork["merge_base"] if fork else None
            ),
            "probes": probe_values,
            "anchors": anchor_values,
            "headings": analyze.headings(root, anchored_decision_paths(projects)),
            "paths": analyze.paths_exist(root, referenced_paths(projects)),
            "hygiene": analyze.hygiene(root),
            "images": image_hashes,
        }
        return facts, blobs, [*problems, *anchor_problems]
    finally:
        gitfacts.remove_clone(tmp)


def aggregates(
    projects: dict[str, dict[str, Any]], repos: dict[str, Any], public_count: int
) -> dict[str, int]:
    """Compute the aggregates over shown repositories that have facts."""
    present = [p for p in projects.values() if p["repo"] in repos]
    shown = {p["repo"] for p in present}
    result = {name: 0 for name in AGG_CONTROLS}
    for repo in shown:
        controls = repos[repo]["controls"]
        for name in AGG_CONTROLS:
            result[name] += 1 if controls.get(name) is True else 0
    result["shown_repos"] = len(shown)
    result["with_workflows"] = sum(1 for repo in shown if repos[repo]["workflows"])
    result["public_repos"] = public_count
    result["featured_test_functions"] = sum(
        _featured_functions(p, repos[p["repo"]]) for p in present if p["tier"] == "featured"
    )
    return dict(sorted(result.items()))


def _featured_functions(project: dict[str, Any], facts: dict[str, Any]) -> int:
    tests = facts["tests"]
    key = "fork_added_functions" if project["origin"] == "fork" else "functions"
    return int(tests.get(key) or 0)


def render_facts(facts: dict[str, Any]) -> str:
    return json.dumps(facts, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def write_text(path: Path, text: str) -> None:
    """Write text with LF endings; replace the target only once the new file is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def load_existing(path: Path) -> dict[str, Any]:
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read existing {path.name}: {exc}") from None
    if not isinstance(existing, dict) or not isinstance(existing.get("repos"), dict):
        raise ValueError(f"existing {path.name} is not a facts file")
    return existing


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect site facts from public GitHub.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--out", type=Path, help="facts file (default: <root>/data/facts.json)")
    parser.add_argument(
        "--hygiene", action="store_true", help="print hygiene findings and write nothing"
    )
    parser.add_argument(
        "--only", nargs="+", metavar="REPO", help="collect only these repositories and merge"
    )
    return parser.parse_args(argv)


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def gather(
    client: github.Client,
    deps: Deps,
    targets: dict[str, list[dict[str, Any]]],
    authors: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, bytes]], list[str]]:
    """Collect every target; failures are returned as messages, never raised."""
    repos: dict[str, Any] = {}
    blobs: dict[str, dict[str, bytes]] = {}
    failures: list[str] = []
    for repo, projects in targets.items():
        try:
            facts, images, problems = collect_repo(client, deps, repo, projects, authors)
        except EXPECTED_ERRORS as exc:
            failures.append(f"{repo}: {exc}")
            continue
        repos[repo] = facts
        blobs[repo] = images
        for problem in problems:
            _say("warning " + format_problem(problem))
    return repos, blobs, failures


def print_hygiene(repos: dict[str, Any]) -> None:
    for repo in sorted(repos):
        for finding in repos[repo]["hygiene"]:
            print(f"{repo} {finding['rule']} {finding['path']}")


def main(argv: Sequence[str] | None = None, deps: Deps | None = None) -> int:
    args = parse_args(argv)
    deps = deps or Deps()
    root: Path = args.root
    out: Path = args.out or root / "data" / "facts.json"
    loaded, problems = content.load_content(root)
    if problems:
        for problem in problems:
            _say(format_problem(problem))
        return 1
    projects = loaded["projects"]
    shown = shown_repos(projects)
    unknown = sorted(set(args.only or []) - set(shown))
    if unknown:
        _say("not a shown repository: " + ", ".join(unknown))
        return 1
    targets = {r: shown[r] for r in (sorted(set(args.only)) if args.only else shown)}
    try:
        fetch = deps.fetch or github.make_fetch(github.get_token())
        client = github.Client(fetch, str(loaded["site"]["person"]["handle"]))
        public = sorted(str(r["name"]) for r in client.list_public_repos())
        existing = load_existing(out) if args.only else {}
    except EXPECTED_ERRORS as exc:
        _say(f"collect failed: {exc}")
        return 1
    missing = sorted(set(targets) - set(public))
    if missing:
        _say("not a public repository: " + ", ".join(missing))
        return 1
    repos, blobs, failures = gather(client, deps, targets, root / "tools" / "authors.toml")
    if failures:
        for failure in failures:
            _say("failed " + failure)
        _say("facts file not written")
        return 1
    if args.hygiene:
        print_hygiene(repos)
        return 0
    merged = {**existing.get("repos", {}), **repos}
    facts = {
        "schema": SCHEMA,
        "owner": client.owner,
        "collected_at": deps.now(),
        "public_repos": public,
        "repos": dict(sorted(merged.items())),
        "aggregates": aggregates(projects, merged, len(public)),
    }
    try:
        write_images(root / "data" / "images", blobs)
        write_text(out, render_facts(facts))
    except OSError as exc:
        _say(f"cannot write output: {exc.strerror or exc}")
        return 1
    return 0


def write_images(folder: Path, blobs: dict[str, dict[str, bytes]]) -> None:
    for repo, files in blobs.items():
        target = folder / repo
        if target.exists():
            shutil.rmtree(target)
        for rel, data in files.items():
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


if __name__ == "__main__":
    raise SystemExit(main())

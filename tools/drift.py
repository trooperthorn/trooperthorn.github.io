"""Report which rendered numbers and repositories changed between two facts files.

Usage:
    python tools/drift.py <old facts.json> <new facts.json> [--root <repo root>]

Prints a Markdown report: one table row per token use whose resolved value changed, then
the repositories whose sha changed and those added to or removed from public_repos.
Exits 0 with a 'No rendered numbers changed' line when no token value changed.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sitelib import content, tokens
from sitelib.problems import format_problem

NO_CHANGE = "No rendered numbers changed."
MISSING = "missing"
SHA_WIDTH = 7


class Change:
    """A token use whose resolved value differs between the two facts."""

    def __init__(self, token: str, old: int | None, new: int | None, file: str, field: str):
        self.token = token
        self.old = old
        self.new = new
        self.file = file
        self.field = field

    def key(self) -> tuple[str, str, str]:
        return (self.token, self.file, self.field)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Report drift between two facts files.")
    parser.add_argument("old", type=Path, help="previous facts.json")
    parser.add_argument("new", type=Path, help="refreshed facts.json")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    return parser.parse_args(argv)


def load_json(path: Path) -> dict[str, Any]:
    """Read a facts file; raises ValueError with a readable message on any failure."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: cannot read facts: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: facts must be a JSON object")
    return data


def find_changes(
    old: dict[str, Any], new: dict[str, Any], fields: Sequence[tuple[str, str, str]]
) -> list[Change]:
    """Return every token use in fields whose value differs, sorted by token, file, field."""
    resolve_old = tokens.make_resolver(old)
    resolve_new = tokens.make_resolver(new)
    changes = []
    for file, field, text in fields:
        for token in tokens.find_tokens(text):
            before, after = resolve_old(token.path), resolve_new(token.path)
            if before != after:
                changes.append(Change(token.raw, before, after, file, field))
    return sorted(changes, key=Change.key)


def _repos(facts: dict[str, Any]) -> dict[str, Any]:
    repos = facts.get("repos")
    return repos if isinstance(repos, dict) else {}


def _public(facts: dict[str, Any]) -> set[str]:
    names = facts.get("public_repos")
    return {n for n in names if isinstance(n, str)} if isinstance(names, list) else set()


def sha_changes(old: dict[str, Any], new: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Return (repo, old sha, new sha) for every repo whose sha differs; absent shows missing."""
    before, after = _repos(old), _repos(new)
    found = []
    for name in sorted(set(before) | set(after)):
        a, b = _sha(before.get(name)), _sha(after.get(name))
        if a != b:
            found.append((name, _short(a), _short(b)))
    return found


def _sha(entry: Any) -> Any:
    return entry.get("sha") if isinstance(entry, dict) else None


def _short(sha: Any) -> str:
    return sha[:SHA_WIDTH] if isinstance(sha, str) and sha else MISSING


def _value(value: int | None) -> str:
    return MISSING if value is None else str(value)


def _table(changes: list[Change]) -> list[str]:
    lines = ["| Token | Old | New | File and field |", "| --- | --- | --- | --- |"]
    for c in changes:
        where = f"`{c.file}` `{c.field}`"
        lines.append(f"| `{c.token}` | {_value(c.old)} | {_value(c.new)} | {where} |")
    return lines


def _section(title: str, items: list[str]) -> list[str]:
    return ["", f"## {title}", ""] + items if items else []


def render_report(
    changes: list[Change], shas: list[tuple[str, str, str]], added: list[str], removed: list[str]
) -> str:
    """Return the Markdown report; deterministic for the same inputs."""
    lines = ["# Facts drift", ""]
    lines += _table(changes) if changes else [NO_CHANGE]
    sha_items = [f"- `{n}`: `{a}` to `{b}`" for n, a, b in shas]
    lines += _section("Repositories with a new sha", sha_items)
    lines += _section("Repositories added to public_repos", [f"- `{n}`" for n in added])
    lines += _section("Repositories removed from public_repos", [f"- `{n}`" for n in removed])
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        old, new = load_json(args.old), load_json(args.new)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    data, problems = content.load_content(args.root)
    if problems:
        for problem in problems:
            print(format_problem(problem), file=sys.stderr)
        return 1
    fields = list(content.prose_fields(data["site"], data["projects"]))
    added = sorted(_public(new) - _public(old))
    removed = sorted(_public(old) - _public(new))
    report = render_report(find_changes(old, new, fields), sha_changes(old, new), added, removed)
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

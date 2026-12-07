"""Offline gate for the site: content rules before the build, output rules after it.

Usage:
    python tools/check.py --pre | --post [--strict] [--root <repo root>]

Prints one '<RULE> <file>: <message>' line per failure and exits 1 on any failure.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sitelib import assets, content, estate, prerules
from sitelib.problems import Problem, format_problem

FACTS_FILE = "data/facts.json"


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check site content and output.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pre", action="store_true", help="run the pre-build content rules")
    mode.add_argument("--post", action="store_true", help="run the post-build rules over dist/")
    parser.add_argument("--strict", action="store_true", help="also run the release-only rules")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    return parser.parse_args(argv)


def load_facts(root: Path) -> tuple[dict[str, Any] | None, list[Problem]]:
    """Read data/facts.json. Returns (facts or None, problems)."""
    path = root / FACTS_FILE
    try:
        facts = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, [Problem(content.RULE, FACTS_FILE, "file is missing; run collect.py")]
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return None, [Problem(content.RULE, FACTS_FILE, f"cannot parse JSON: {exc}")]
    except OSError as exc:
        return None, [Problem(content.RULE, FACTS_FILE, f"cannot read file: {exc.strerror or exc}")]
    if not isinstance(facts, dict):
        return None, [Problem(content.RULE, FACTS_FILE, "facts must be a JSON object")]
    return facts, []


def run_pre(root: Path, strict: bool = False, now: datetime | None = None) -> list[Problem]:
    """Run every pre-build content rule and return all problems, grouped by rule.

    strict adds the release-only FRESH rule, judged against now (UTC clock by default).
    """
    data, problems = content.load_content(root)
    facts, facts_problems = load_facts(root)
    site, projects, excluded = data["site"], data["projects"], data["excluded"]
    problems = problems + facts_problems
    if facts is not None:
        problems += prerules.check_tokens(site, projects, facts)
    problems += prerules.check_bare_numbers(site, projects)
    problems += prerules.check_authorship(site, projects)
    if facts is not None:
        problems += prerules.check_claim_enforced(projects, facts)
    problems += prerules.check_claim_scope(projects)
    problems += prerules.check_known_limits(projects)
    if facts is not None:
        problems += estate.check_complete(projects, excluded, facts)
        problems += estate.check_link(site, projects, excluded, facts)
        problems += estate.check_diagram(projects, facts)
        problems += estate.check_image_hash(projects, facts)
    problems += assets.check_font_hash(root)
    problems += assets.check_contrast(root)
    if strict and facts is not None:
        problems += assets.check_fresh(facts, now or datetime.now(UTC))
    return problems


def main(argv: Sequence[str] | None = None, now: datetime | None = None) -> int:
    args = parse_args(argv)
    if args.post:
        print("post-build rules are not implemented yet", file=sys.stderr)
        return 2
    problems = run_pre(args.root, args.strict, now)
    for problem in problems:
        print(format_problem(problem))
    if problems:
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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

from sitelib import assets, content, estate, htmlrules, postrules, prerules
from sitelib.problems import Problem, format_problem

FACTS_FILE = "data/facts.json"
DIST = "dist"
CONTENT = "content"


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
    problems += prerules.check_risk_links(site, projects)
    problems += prerules.check_known_limits(projects)
    problems += prerules.check_description_length(site, projects)
    if facts is not None:
        problems += estate.check_complete(site, projects, excluded, facts)
        problems += estate.check_link(site, projects, excluded, facts)
        problems += estate.check_diagram(projects, facts)
        problems += estate.check_image_hash(projects, facts)
    problems += assets.check_font_hash(root)
    problems += assets.check_static_image_hash(root)
    problems += assets.check_contrast(root)
    if strict and facts is not None:
        problems += assets.check_fresh(facts, now or datetime.now(UTC))
    return problems


def _html_problems(root: Path) -> list[Problem]:
    """Run the HTML rules over every page in dist/, grouped by rule."""
    dist = root / DIST
    pages = [
        (name, htmlrules.parse_page(text), name[len(DIST) + 1 :])
        for name, text in postrules.text_files(root, DIST)
        if name.lower().endswith((".html", ".htm"))
    ]
    problems = [p for name, page, _ in pages for p in htmlrules.check_csp(name, page)]
    problems += [p for name, page, _ in pages for p in htmlrules.check_no_script(name, page)]
    for name, page, rel in pages:
        problems += htmlrules.check_internal_links(name, page, dist, rel)
    problems += [p for name, page, _ in pages for p in htmlrules.check_basics(name, page)]
    return problems


def run_post(root: Path, strict: bool = False) -> list[Problem]:
    """Run every post-build rule over dist/ (and content/ for addresses and sentinels).

    Rules: EMDASH, ATTRIBUTION, PRIVATE-ADDR, SITEMAP, SECURITY-TXT, the HTML rules, and with
    strict the release-only SENTINEL rule.
    """
    if not (root / DIST).is_dir():
        return [Problem(htmlrules.HTML_BASICS, DIST, "directory is missing; run build.py")]
    built = list(postrules.text_files(root, DIST))
    source = list(postrules.text_files(root, CONTENT))
    problems = postrules.unreadable_text(root, DIST) + postrules.unreadable_text(root, CONTENT)
    problems += postrules.check_emdash(built)
    problems += postrules.check_attribution(built)
    problems += postrules.check_private_addr(built + source)
    problems += postrules.check_sitemap(root, DIST)
    problems += postrules.check_security_txt(root, DIST)
    if strict:
        problems += postrules.check_sentinel(built + source)
    return problems + _html_problems(root)


def main(argv: Sequence[str] | None = None, now: datetime | None = None) -> int:
    args = parse_args(argv)
    if args.post:
        problems = run_post(args.root, args.strict)
    else:
        problems = run_pre(args.root, args.strict, now)
    for problem in problems:
        print(format_problem(problem))
    if problems:
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

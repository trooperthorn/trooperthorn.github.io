"""Build the static site into dist/. Offline: reads content, data, templates and static.

Usage:
    python tools/build.py [--out dist] [--root <repo root>]

Writes every page, copies static files and images, publishes facts.json, and ends with
SHA256SUMS. Prints one '<RULE> <file>: <message>' line per problem and exits 1 if any.
"""

import argparse
import hashlib
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from string import Template

from check import load_facts
from sitelib import content, render, render_policy, render_project
from sitelib.problems import Problem, format_problem
from sitelib.promote import apply_promotions
from sitelib.tokens import make_resolver

NOJEKYLL = ".nojekyll"
SUMS = "SHA256SUMS"
TEXT_SUFFIXES = frozenset({".css", ".svg", ".txt", ".json", ".html", ".md"})
RULE = "BUILD"


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the site into dist/.")
    parser.add_argument("--out", type=Path, default=Path("dist"), help="output folder")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    return parser.parse_args(argv)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def copy_file(source: Path, target: Path) -> None:
    """Copy bytes, turning CRLF into LF in text files so output never depends on checkout."""
    target.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    if source.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n")
    target.write_bytes(data)


def copy_tree(source: Path, target: Path) -> None:
    for path in sorted(source.rglob("*")):
        if path.is_file():
            copy_file(path, target / path.relative_to(source))


def prepare_out(out: Path) -> list[Problem]:
    """Empty a previous build folder. Refuses a non-empty folder that is not a build."""
    if out.exists() and (
        not out.is_dir() or (any(out.iterdir()) and not (out / NOJEKYLL).exists())
    ):
        return [Problem(RULE, str(out), f"refusing to replace a folder with no {NOJEKYLL} marker")]
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    return []


def sums_text(out: Path) -> str:
    """sha256sum -c input for every file under out except SHA256SUMS, sorted by path."""
    lines = []
    for path in sorted(p for p in out.rglob("*") if p.is_file()):
        rel = path.relative_to(out).as_posix()
        if rel != SUMS:
            lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {rel}")
    lines.sort(key=lambda line: line[66:])
    return "\n".join(lines) + "\n"


def make_context(root: Path) -> tuple[render.Context | None, list[Problem]]:
    data, problems = content.load_content(root)
    facts, facts_problems = load_facts(root)
    problems += facts_problems
    template_path = root / "templates" / "base.html"
    if not template_path.is_file():
        problems.append(Problem(RULE, "templates/base.html", "file is missing"))
    if problems or facts is None:
        return None, problems
    projects, promote_problems = apply_promotions(data["projects"], facts)
    template = Template(template_path.read_text(encoding="utf-8"))
    ctx = render.Context(
        data["site"], projects, data["excluded"], facts, make_resolver(facts), template
    )
    return ctx, promote_problems


def write_pages(ctx: render.Context, out: Path) -> None:
    write_text(out / "index.html", render.index_page(ctx))
    write_text(out / "security.html", render_policy.security_page(ctx))
    write_text(out / "method.html", render_policy.method_page(ctx))
    write_text(out / "404.html", render.not_found_page(ctx))
    for slug, project in render.ordered(ctx.projects, "featured"):
        write_text(
            out / "projects" / f"{slug}.html", render_project.project_page(ctx, slug, project)
        )


def copy_assets(root: Path, out: Path) -> None:
    for name in ("static", "data/images"):
        folder = root / name
        if folder.is_dir():
            copy_tree(folder, out / ("images" if name == "data/images" else name))
    copy_file(root / "data" / "facts.json", out / "facts.json")
    write_text(out / NOJEKYLL, "")


def build(root: Path, out: Path) -> list[Problem]:
    """Build the site and return every problem; on any problem dist is not left half-built."""
    ctx, problems = make_context(root)
    if ctx is None or problems:
        return problems
    problems = prepare_out(out)
    if problems:
        return problems
    write_pages(ctx, out)
    if ctx.problems:
        shutil.rmtree(out)
        return list(dict.fromkeys(ctx.problems))
    copy_assets(root, out)
    write_text(out / SUMS, sums_text(out))
    return []


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    out = args.out if args.out.is_absolute() else args.root / args.out
    problems = build(args.root, out)
    for problem in problems:
        print(format_problem(problem))
    if problems:
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

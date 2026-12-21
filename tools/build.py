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
from sitelib import assets, content, icons, render, render_policy, render_project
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


def unsafe_out(out: Path, root: Path) -> list[Problem]:
    """Reasons not to delete out: not a previous build, a repository, or root or its ancestor."""
    if not out.exists():
        return []
    reasons = []
    resolved, base = out.resolve(), root.resolve()
    if not out.is_dir():
        reasons.append("it is not a folder")
    elif any(out.iterdir()) and not ((out / NOJEKYLL).exists() and (out / SUMS).is_file()):
        reasons.append(f"it has no {NOJEKYLL} and {SUMS} build markers")
    if (out / ".git").exists():
        reasons.append("it contains .git")
    if resolved == base or resolved in base.parents:
        reasons.append("it is the repository root or contains it")
    message = "refusing to replace this folder: "
    return [Problem(RULE, str(out), message + reason) for reason in reasons]


def prepare_out(out: Path, root: Path) -> list[Problem]:
    """Empty a previous build folder. Refuses a non-empty folder that is not a build."""
    problems = unsafe_out(out, root)
    if problems:
        return problems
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
    share = root / "static" / assets.SHARE_IMAGE
    if share.is_file():
        ctx.share_size = assets.png_size(share.read_bytes())
    return ctx, promote_problems


def write_pages(ctx: render.Context, out: Path) -> None:
    write_text(out / "index.html", render.index_page(ctx))
    write_text(out / "security.html", render_policy.security_page(ctx))
    write_text(out / "method.html", render_policy.method_page(ctx))
    write_text(out / "404.html", render.not_found_page(ctx))
    write_text(out / "projects" / "index.html", render.projects_index_page(ctx))
    for slug, project in render.ordered(ctx.projects, "featured"):
        write_text(
            out / "projects" / f"{slug}.html", render_project.project_page(ctx, slug, project)
        )
    for entry in render.private_projects(ctx):
        write_text(
            out / "projects" / f"{entry['slug']}.html", render_project.private_page(ctx, entry)
        )


def sitemap_paths(ctx: render.Context) -> list[str]:
    """URL paths of every published page except 404, in a fixed order."""
    paths = ["/", "/security.html", "/method.html", "/projects/"]
    for slug, _project in render.ordered(ctx.projects, "featured"):
        paths.append(f"/projects/{slug}.html")
    paths += [f"/projects/{entry['slug']}.html" for entry in render.private_projects(ctx)]
    return paths


def write_discovery(ctx: render.Context, out: Path) -> None:
    """Write robots.txt and sitemap.xml; every URL is built from person.site_url."""
    base = ctx.site["person"]["site_url"].rstrip("/")
    write_text(out / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")
    locs = "".join(
        f"  <url><loc>{render.esc(base + path)}</loc></url>\n" for path in sitemap_paths(ctx)
    )
    write_text(
        out / "sitemap.xml",
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + locs + "</urlset>\n",
    )


def write_security_txt(ctx: render.Context, out: Path) -> None:
    """Write .well-known/security.txt only when site.toml opts in with private_reporting."""
    if not render_policy.private_reporting(ctx):
        return
    text = render_policy.security_txt(ctx)
    if text is None:
        message = "security.txt needs an allowed contact URL and a parseable collected_at"
        ctx.problems.append(Problem(RULE, "content/site.toml", message))
        return
    write_text(out / ".well-known" / "security.txt", text)


def reviewed_images(ctx: render.Context) -> list[tuple[str, str]]:
    """(repo, path) of every image that content marks reviewed on a project that has a page."""
    found = []
    for _slug, project in render.ordered(ctx.projects, "featured"):
        for image in project.get("image", []):
            if image.get("reviewed") is True:
                found.append((project["repo"], image["path"]))
    return sorted(set(found))


def copy_images(ctx: render.Context, root: Path, out: Path) -> None:
    """Publish only reviewed images listed by content, never other files under data/images."""
    base = (root / "data" / "images").resolve()
    for repo, rel in reviewed_images(ctx):
        source = (base / repo / rel).resolve()
        if base in source.parents and source.is_file():
            copy_file(source, out / "images" / repo / rel)


def copy_assets(ctx: render.Context, root: Path, out: Path) -> None:
    if (root / "static").is_dir():
        copy_tree(root / "static", out / "static")
    icons.write_icons(out)
    copy_images(ctx, root, out)
    copy_file(root / "data" / "facts.json", out / "facts.json")
    write_text(out / NOJEKYLL, "")


def build(root: Path, out: Path) -> list[Problem]:
    """Build the site and return every problem; on any problem dist is not left half-built."""
    ctx, problems = make_context(root)
    if ctx is None or problems:
        return problems
    problems = prepare_out(out, root)
    if problems:
        return problems
    write_pages(ctx, out)
    write_discovery(ctx, out)
    write_security_txt(ctx, out)
    if ctx.problems:
        shutil.rmtree(out)
        return list(dict.fromkeys(ctx.problems))
    copy_assets(ctx, root, out)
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

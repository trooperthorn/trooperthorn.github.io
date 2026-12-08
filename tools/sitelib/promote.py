"""Promotion: a project whose promote.when_paths all exist takes the slot of promote.replaces."""

from typing import Any

from sitelib import content
from sitelib.problems import Problem

RULE = "PROMOTE"
_GROUP_BY_KIND = {
    "integration": "integrations",
    "app": "apps",
    "card": "cards",
    "analysis": "analysis",
    "docs": "analysis",
}


def default_group(project: dict[str, Any]) -> str:
    """Table group for a project that was featured and has no group of its own."""
    if project.get("origin") == "fork":
        return "forks"
    return _GROUP_BY_KIND.get(str(project.get("kind")), "analysis")


def paths_ready(project: dict[str, Any], facts: dict[str, Any]) -> bool:
    """True when every promote.when_paths entry is true in facts for the project's repo."""
    repos = facts.get("repos")
    repo = repos.get(project.get("repo")) if isinstance(repos, dict) else None
    paths = repo.get("paths") if isinstance(repo, dict) else None
    wanted = project["promote"]["when_paths"]
    return isinstance(paths, dict) and bool(wanted) and all(paths.get(p) is True for p in wanted)


def _errors(projects: dict[str, dict[str, Any]], slug: str, target: str) -> list[str]:
    errors = []
    if target not in projects:
        return [f"promote.replaces names '{target}', which is not a project"]
    if projects[target].get("tier") != "featured":
        errors.append(f"promote.replaces names '{target}', which is not featured")
    errors.extend(
        f"a promoted project needs {key}"
        for key in content.FEATURED_REQUIRED
        if not projects[slug].get(key)
    )
    return errors


def apply_promotions(
    projects: dict[str, dict[str, Any]], facts: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], list[Problem]]:
    """Return (projects with promotions applied, problems). The input is not modified.

    Projects are visited in slug order. A promotion that cannot be applied cleanly (the
    target is missing or not featured, or the promoted project lacks featured fields) is
    skipped and reported, so the build never shows a half-described featured project.
    """
    result = {slug: dict(project) for slug, project in projects.items()}
    problems: list[Problem] = []
    for slug in sorted(result):
        project = result[slug]
        if "promote" not in project or project.get("tier") == "featured":
            continue
        if not paths_ready(project, facts):
            continue
        target = project["promote"]["replaces"]
        errors = _errors(result, slug, target)
        problems.extend(Problem(RULE, content.project_file(slug), e) for e in errors)
        if errors:
            continue
        replaced = result[target]
        project["order"] = replaced.get("order", project.get("order", 0))
        project["tier"] = "featured"
        replaced["tier"] = "table"
        replaced.setdefault("group", default_group(replaced))
    return result, problems

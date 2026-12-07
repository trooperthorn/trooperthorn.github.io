"""Load and validate content/site.toml, content/projects/*.toml and content/excluded.toml."""

import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sitelib.problems import Problem

RULE = "SCHEMA"

AI_DISCLOSURE = frozenset({"process", "summary", "off"})
KINDS = frozenset({"integration", "app", "card", "analysis", "docs"})
ORIGINS = frozenset({"original", "fork", "rework"})
TIERS = frozenset({"featured", "table", "footnote"})
GROUPS = frozenset({"integrations", "apps", "cards", "forks", "analysis"})
TRANSPORT_KINDS = frozenset({"serial", "ble", "lan_tcp", "lan_udp", "cloud_https", "internal"})
PROBE_METHODS = frozenset({"ast_decorated", "ast_call_count", "regex_count", "literal_count"})
CONTROLS = frozenset({"access", "audit", "secrets", "input", "transport", "supply_chain"})
STATUSES = frozenset({"enforced", "best_effort", "cosmetic", "advisory", "intent", "unverified"})
EXCLUDE_REASONS = frozenset(
    {
        "scaffold", "not-ready", "untested", "unverified", "sanitize", "auth-bypass",
        "trivial-fork", "library-fork", "reference-clone", "non-ha", "self",
        "upstream-mirror", "docs-only",
    }
)  # fmt: skip

SLUG_RE = re.compile(r"^[a-z0-9-]+$")
DRIVE_RE = re.compile(r"^[A-Za-z]:")

# A kind is a name ("str", "int", "bool", "strlist", "path", "pathlist", "rank"),
# ("enum", set), ("table", spec) or ("tables", spec). A spec maps key to (kind, required).
Spec = dict[str, tuple[Any, bool]]

_CODE: Spec = {"path": ("path", True), "anchor": ("str", True)}
_TEST: Spec = {"path": ("path", True), "name": ("str", True)}
_TRANSPORT: Spec = {
    "kind": (("enum", TRANSPORT_KINDS), True),
    "to": ("str", True),
    "label": ("str", False),
    "aux": ("bool", False),
}
_DOC: Spec = {"label": ("str", True), "path": ("path", True)}
_DECISION: Spec = {"label": ("str", True), "path": ("path", True), "anchor": ("str", False)}
_PROMOTE: Spec = {"when_paths": ("pathlist", True), "replaces": ("slug", True)}
_PROBE: Spec = {
    "id": ("str", True),
    "path": ("path", True),
    "method": (("enum", PROBE_METHODS), True),
    "arg": ("str", True),
}
_CLAIM: Spec = {
    "id": ("str", True),
    "control": (("enum", CONTROLS), True),
    "status": (("enum", STATUSES), True),
    "text": ("str", True),
    "code": (("table", _CODE), False),
    "test": (("table", _TEST), False),
    "scope": ("str", False),
    "verify": ("str", False),
    "rank": ("rank", False),
}
_IMAGE: Spec = {
    "path": ("path", True),
    "alt": ("str", True),
    "sha256": ("str", True),
    "reviewed": ("bool", True),
}
PROJECT_SPEC: Spec = {
    "repo": ("str", True),
    "title": ("str", True),
    "kind": (("enum", KINDS), True),
    "origin": (("enum", ORIGINS), True),
    "upstream_ref": ("str", False),
    "tier": (("enum", TIERS), True),
    "order": ("int", True),
    "group": (("enum", GROUPS), False),
    "summary": ("str", True),
    "problem": ("str", False),
    "why": ("str", False),
    "built": ("strlist", False),
    "known_limits": ("strlist", False),
    "transports": (("tables", _TRANSPORT), False),
    "docs": (("tables", _DOC), False),
    "decisions": (("tables", _DECISION), False),
    "promote": (("table", _PROMOTE), False),
    "probe": (("tables", _PROBE), False),
    "claim": (("tables", _CLAIM), False),
    "image": (("tables", _IMAGE), False),
}
SITE_SPEC: Spec = {
    "person": (
        (
            "table",
            {
                "name": ("str", True),
                "handle": ("str", True),
                "role": ("str", True),
                "site_url": ("str", True),
                "site_repo": ("str", True),
            },
        ),
        True,
    ),
    "contact": (("table", {"linkedin": ("str", True), "email": ("str", True)}), True),
    "ai": (("table", {"disclosure": (("enum", AI_DISCLOSURE), True)}), True),
    "copy": (
        (
            "table",
            {
                "pitch": ("str", True),
                "how_i_build": ("str", True),
                "about": ("strlist", True),
                "method": ("strlist", True),
            },
        ),
        True,
    ),
    "career": (
        (
            "tables",
            {
                "role": ("str", True),
                "org": ("str", True),
                "from": ("int", True),
                "to": ("int", False),
                "note": ("str", False),
            },
        ),
        False,
    ),
}
EXCLUDED_SPEC: Spec = {
    "repo": (
        (
            "tables",
            {"name": ("str", True), "reason": (("enum", EXCLUDE_REASONS), True)},
        ),
        False,
    ),
}
FEATURED_REQUIRED = ("problem", "why", "built", "known_limits")


def path_error(value: str) -> str | None:
    """Return why value is not a repository-relative forward-slash path, or None."""
    if not value:
        return "path is empty"
    if "\\" in value:
        return "path uses a backslash"
    if value.startswith("/") or DRIVE_RE.match(value):
        return "path is absolute or has a drive letter"
    if any(part in ("", "..") for part in value.split("/")):
        return "path has an empty or '..' segment"
    return None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_value(value: Any, kind: Any, where: str) -> list[str]:
    if isinstance(kind, tuple):
        return _check_composite(value, kind, where)
    if kind == "str":
        return [] if isinstance(value, str) and value else [f"{where} must be a non-empty string"]
    if kind == "int":
        return [] if _is_int(value) else [f"{where} must be an integer"]
    if kind == "rank":
        ok = _is_int(value) and 1 <= value <= 5
        return [] if ok else [f"{where} must be an integer from 1 to 5"]
    if kind == "bool":
        return [] if isinstance(value, bool) else [f"{where} must be true or false"]
    if kind == "slug":
        ok = isinstance(value, str) and SLUG_RE.match(value)
        return [] if ok else [f"{where} must be a slug of lower-case letters, digits, dashes"]
    if kind == "path":
        if not isinstance(value, str):
            return [f"{where} must be a string path"]
        reason = path_error(value)
        return [f"{where}: {reason}"] if reason else []
    return _check_list(value, kind, where)


def _check_list(value: Any, kind: str, where: str) -> list[str]:
    item_kind = {"strlist": "str", "pathlist": "path"}[kind]
    if not isinstance(value, list):
        return [f"{where} must be a list"]
    errors: list[str] = []
    for index, item in enumerate(value):
        errors.extend(_check_value(item, item_kind, f"{where}[{index}]"))
    return errors


def _check_composite(value: Any, kind: tuple[str, Any], where: str) -> list[str]:
    name, arg = kind
    if name == "enum":
        if value in arg and isinstance(value, str):
            return []
        return [f"{where} must be one of {', '.join(sorted(arg))}"]
    if name == "table":
        return check_table(value, arg, where)
    if not isinstance(value, list):
        return [f"{where} must be a list of tables"]
    errors: list[str] = []
    for index, item in enumerate(value):
        errors.extend(check_table(item, arg, f"{where}[{index}]"))
    return errors


def check_table(value: Any, spec: Spec, where: str) -> list[str]:
    """Return one message per violation of spec in value."""
    if not isinstance(value, dict):
        return [f"{where} must be a table"]
    errors = [f"{where}: unknown key '{key}'" for key in sorted(value) if key not in spec]
    for key, (kind, required) in spec.items():
        if key not in value:
            if required:
                errors.append(f"{where}: missing required key '{key}'")
            continue
        errors.extend(_check_value(value[key], kind, f"{where}.{key}"))
    return errors


def _tier_errors(project: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if project.get("origin") == "rework" and "upstream_ref" not in project:
        errors.append("origin 'rework' requires upstream_ref")
    if project.get("tier") == "table" and "group" not in project:
        errors.append("tier 'table' requires group")
    if project.get("tier") == "featured":
        errors.extend(
            f"tier 'featured' requires {key}" for key in FEATURED_REQUIRED if key not in project
        )
    return errors


def _read_toml(path: Path, rel: str, problems: list[Problem]) -> dict[str, Any] | None:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(Problem(RULE, rel, "file is missing"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        problems.append(Problem(RULE, rel, f"cannot parse TOML: {exc}"))
    return None


def _load_checked(
    path: Path, rel: str, spec: Spec, extra: Any, problems: list[Problem]
) -> dict[str, Any]:
    raw = _read_toml(path, rel, problems)
    if raw is None:
        return {}
    errors = check_table(raw, spec, "document")
    if not errors and extra is not None:
        errors = extra(raw)
    problems.extend(Problem(RULE, rel, message) for message in errors)
    return raw


def load_content(root: Path) -> tuple[dict[str, Any], list[Problem]]:
    """Load all content under root. Returns ({'site', 'projects', 'excluded'}, problems)."""
    problems: list[Problem] = []
    site = _load_checked(
        root / "content" / "site.toml", "content/site.toml", SITE_SPEC, None, problems
    )
    excluded = _load_checked(
        root / "content" / "excluded.toml", "content/excluded.toml", EXCLUDED_SPEC, None, problems
    )
    projects: dict[str, dict[str, Any]] = {}
    folder = root / "content" / "projects"
    for path in sorted(folder.glob("*.toml")) if folder.is_dir() else []:
        rel = f"content/projects/{path.name}"
        if not SLUG_RE.match(path.stem):
            message = "slug (file stem) must be lower-case letters, digits, dashes"
            problems.append(Problem(RULE, rel, message))
            continue
        projects[path.stem] = _load_checked(path, rel, PROJECT_SPEC, _tier_errors, problems)
    data = {"site": site, "projects": projects, "excluded": excluded.get("repo", [])}
    return data, problems


def project_file(slug: str) -> str:
    return f"content/projects/{slug}.toml"


def _site_prose(site: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    file = "content/site.toml"
    for key, value in sorted(site.get("copy", {}).items()):
        if isinstance(value, str):
            yield file, f"copy.{key}", value
        elif isinstance(value, list):
            for index, item in enumerate(value):
                yield file, f"copy.{key}[{index}]", item


def _project_prose(slug: str, project: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    file = project_file(slug)
    for key in ("summary", "problem", "why"):
        if key in project:
            yield file, key, project[key]
    for key in ("built", "known_limits"):
        for index, item in enumerate(project.get(key, [])):
            yield file, f"{key}[{index}]", item
    for index, claim in enumerate(project.get("claim", [])):
        for key in ("text", "scope", "verify"):
            if key in claim:
                yield file, f"claim[{index}].{key}", claim[key]


def prose_fields(
    site: dict[str, Any], projects: dict[str, dict[str, Any]]
) -> Iterator[tuple[str, str, str]]:
    """Yield (file, field_path, text) for every prose field, site first, then by slug."""
    yield from _site_prose(site)
    for slug in sorted(projects):
        yield from _project_prose(slug, projects[slug])

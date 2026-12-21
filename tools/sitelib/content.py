"""Load and validate content/site.toml, content/projects/*.toml and content/excluded.toml."""

import re
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from sitelib import markup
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
RISK_DECISIONS = frozenset({"avoid", "reduce", "transfer", "accept"})
EXCLUDE_REASONS = frozenset(
    {
        "scaffold", "not-ready", "untested", "unverified", "sanitize", "auth-bypass",
        "trivial-fork", "library-fork", "reference-clone", "non-ha", "self",
        "upstream-mirror", "docs-only", "not-reviewed",
    }
)  # fmt: skip

SLUG_RE = re.compile(r"[a-z0-9-]+")
RESERVED_SLUG = "index"
LINK_RE = re.compile(r"\[[^\]]*\]\([^)]*\)")
REPO_RE = re.compile(r"[A-Za-z0-9._-]+")
DRIVE_RE = re.compile(r"^[A-Za-z]:")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]+")
# Inline markup that ctx.prose would expand; plain fields are rendered with esc() only.
PLAIN_MARKUP_RE = re.compile(r"\{n:|`|\*")
GITHUB_PROFILE_RE = re.compile(r"https://github\.com/[A-Za-z0-9-]+/")

# A kind is a name ("str", "int", "bool", "strlist", "path", "pathlist", "rank", "heading",
# "headinglist", "plain", "plainlist", "token"),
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
_DOC: Spec = {"label": ("str", True), "path": ("path", True), "record": ("bool", False)}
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
    "brief": ("str", False),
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
# Statement headings. A featured project must have FEATURED_HEADINGS, plus
# decisions when it lists decisions; site.toml must have all of SITE_HEADING_KEYS
# and may have OPTIONAL_SITE_HEADING_KEYS.
FEATURED_HEADINGS = ("problem", "built", "claims", "limits", "evidence")
SITE_HEADING_KEYS = ("work", "claims", "how", "everything", "about", "contact")
_PROJECT_HEADINGS: Spec = {key: ("heading", False) for key in (*FEATURED_HEADINGS, "decisions")}
OPTIONAL_SITE_HEADING_KEYS = ("approach", "private", "writing")  # the renderer has a fallback
_SITE_HEADINGS: Spec = {
    key: ("heading", False) for key in (*SITE_HEADING_KEYS, *OPTIONAL_SITE_HEADING_KEYS)
}
PROJECT_SPEC: Spec = {
    "repo": ("reponame", True),
    "title": ("str", True),
    "kind": (("enum", KINDS), True),
    "origin": (("enum", ORIGINS), True),
    "upstream_ref": ("str", False),
    "tier": (("enum", TIERS), True),
    "order": ("int", True),
    "group": (("enum", GROUPS), False),
    "summary": ("str", True),
    "discipline": ("plain", False),
    "page_title": ("plain", False),
    "description": ("plain", False),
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
    "headings": (("table", _PROJECT_HEADINGS), False),
    "image": (("tables", _IMAGE), False),
}
_LEADERSHIP: Spec = {"area": ("plain", True), "text": ("plain", True)}
_RISK: Spec = {
    "risk": ("str", True),
    "decision": (("enum", RISK_DECISIONS), True),
    "treatment": ("str", True),
    "remains": ("str", True),
    "project": ("slug", True),
    "claim": ("str", False),
}
_PRIVATE: Spec = {
    "slug": ("slug", True),
    "title": ("plain", True),
    "description": ("plain", True),
    "summary": ("plain", True),
    "purpose": ("plain", True),
    "features": ("plainlist", True),
}
SITE_SPEC: Spec = {
    "person": (
        (
            "table",
            {
                "name": ("plain", True),
                "handle": ("str", True),
                "role": ("plain", True),
                "site_url": ("str", True),
                "site_repo": ("reponame", True),
                "field": ("plain", False),
                "focus": ("plainlist", False),
            },
        ),
        True,
    ),
    "contact": (
        (
            "table",
            {"linkedin": ("str", True), "email": ("str", True), "github": ("str", False)},
        ),
        True,
    ),
    "ai": (("table", {"disclosure": (("enum", AI_DISCLOSURE), True)}), True),
    "copy": (
        (
            "table",
            {
                "pitch": ("str", True),
                "how_i_build": ("str", True),
                "about": ("strlist", True),
                "method": (("tables", {"term": ("plain", True), "text": ("str", True)}), True),
                "home_title": ("plain", False),
                "home_description": ("plain", False),
                "share_alt": ("plain", False),
                "claims_intro": ("str", False),
                "statement": ("plain", False),
                "leadership": ("plain", False),
                "risk_intro": ("str", False),
                "work_intro": ("str", False),
            },
        ),
        True,
    ),
    "headings": (("table", _SITE_HEADINGS), False),
    "verification": (
        ("table", {"google": ("token", False), "bing": ("token", False)}),
        False,
    ),
    "expertise": (
        (
            "table",
            {
                "domains": ("plainlist", False),
                "frameworks": ("plainlist", False),
                "sectors": ("plainlist", False),
                "talks": ("plainlist", False),
            },
        ),
        False,
    ),
    "leadership": (("tables", _LEADERSHIP), False),
    "risk": (("tables", _RISK), False),
    "private": (("tables", _PRIVATE), False),
    "security": (("table", {"private_reporting": ("bool", False)}), False),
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
            {"name": ("reponame", True), "reason": (("enum", EXCLUDE_REASONS), True)},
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
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return "path has a control character"
    if "%" in value:
        return "path has a percent sign"
    if any(part in ("", ".", "..") for part in value.split("/")):
        return "path has an empty, '.' or '..' segment"
    return None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_value(value: Any, kind: Any, where: str) -> list[str]:
    if isinstance(kind, tuple):
        return _check_composite(value, kind, where)
    if kind == "str":
        return [] if isinstance(value, str) and value else [f"{where} must be a non-empty string"]
    if kind == "heading":
        if not isinstance(value, str) or not value:
            return [f"{where} must be a non-empty string"]
        if "\u2014" in value:
            return [f"{where} must not contain an em dash"]
        return [f"{where} must not contain a link"] if LINK_RE.search(value) else []
    if kind == "plain":
        errors = _check_value(value, "heading", where)
        if not errors and PLAIN_MARKUP_RE.search(value):
            errors.append(
                f"{where} is shown as plain text, so it must not contain a {{n:...}} token, "
                "backticks or asterisks"
            )
        return errors
    if kind == "token":
        ok = isinstance(value, str) and TOKEN_RE.fullmatch(value)
        return [] if ok else [f"{where} must be a token of letters, digits, dashes, underscores"]
    if kind == "int":
        return [] if _is_int(value) else [f"{where} must be an integer"]
    if kind == "rank":
        ok = _is_int(value) and 1 <= value <= 5
        return [] if ok else [f"{where} must be an integer from 1 to 5"]
    if kind == "bool":
        return [] if isinstance(value, bool) else [f"{where} must be true or false"]
    if kind == "slug":
        ok = isinstance(value, str) and SLUG_RE.fullmatch(value)
        return [] if ok else [f"{where} must be a slug of lower-case letters, digits, dashes"]
    if kind == "reponame":
        ok = isinstance(value, str) and REPO_RE.fullmatch(value) and value not in (".", "..")
        return [] if ok else [f"{where} must be a bare repository name"]
    if kind == "path":
        if not isinstance(value, str):
            return [f"{where} must be a string path"]
        reason = path_error(value)
        return [f"{where}: {reason}"] if reason else []
    return _check_list(value, kind, where)


def _check_list(value: Any, kind: str, where: str) -> list[str]:
    item_kind = {
        "strlist": "str", "pathlist": "path", "headinglist": "heading", "plainlist": "plain"
    }[kind]
    if not isinstance(value, list):
        return [f"{where} must be a list"]
    errors: list[str] = []
    for index, item in enumerate(value):
        errors.extend(_check_value(item, item_kind, f"{where}[{index}]"))
    return errors


def _check_composite(value: Any, kind: tuple[str, Any], where: str) -> list[str]:
    name, arg = kind
    if name == "enum":
        if isinstance(value, str) and value in arg:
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


def _missing_headings(headings: Any, keys: Iterable[str], label: str) -> list[str]:
    """One message per required statement heading that is absent (a bad value is reported by
    the table check, so only absence is reported here)."""
    have = headings if isinstance(headings, dict) else {}
    return [f"{label} requires headings.{key}" for key in keys if key not in have]


def _tier_errors(project: dict[str, Any]) -> list[str]:
    """Tier-dependent rules. A key present under a misspelled name is not also reported missing."""
    present = set(project) | {str(key).replace("-", "_") for key in project}
    errors: list[str] = []
    if project.get("origin") == "rework" and "upstream_ref" not in present:
        errors.append("origin 'rework' requires upstream_ref")
    if project.get("tier") == "table" and "group" not in present:
        errors.append("tier 'table' requires group")
    if project.get("tier") == "featured":
        errors.extend(
            f"tier 'featured' requires {key}" for key in FEATURED_REQUIRED if key not in present
        )
    if project.get("tier") == "featured" or "promote" in project:
        keys = list(FEATURED_HEADINGS)
        if project.get("decisions"):
            keys.insert(keys.index("evidence"), "decisions")
        label = "featured or promoted project"
        errors.extend(_missing_headings(project.get("headings"), keys, label))
    return errors


def _site_errors(site: dict[str, Any]) -> list[str]:
    errors = _missing_headings(site.get("headings"), SITE_HEADING_KEYS, "site.toml")
    contact = site.get("contact")
    github = contact.get("github") if isinstance(contact, dict) else None
    if isinstance(github, str) and not (
        GITHUB_PROFILE_RE.fullmatch(github) and markup.link_allowed(github)
    ):
        errors.append(
            "contact.github must be an allowed https GitHub profile URL "
            "with a trailing slash, such as https://github.com/<handle>/"
        )
    return errors


def _read_toml(path: Path, rel: str, problems: list[Problem]) -> dict[str, Any] | None:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(Problem(RULE, rel, "file is missing"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        problems.append(Problem(RULE, rel, f"cannot parse TOML: {exc}"))
    except OSError as exc:
        problems.append(Problem(RULE, rel, f"cannot read file: {exc.strerror or exc}"))
    return None


def _load_checked(
    path: Path, rel: str, spec: Spec, extra: Any, problems: list[Problem]
) -> dict[str, Any]:
    raw = _read_toml(path, rel, problems)
    if raw is None:
        return {}
    errors = check_table(raw, spec, "document")
    if extra is not None and isinstance(raw, dict):
        errors = errors + extra(raw)
    problems.extend(Problem(RULE, rel, message) for message in errors)
    return raw


def load_content(root: Path) -> tuple[dict[str, Any], list[Problem]]:
    """Load all content under root. Returns ({'site', 'projects', 'excluded'}, problems)."""
    problems: list[Problem] = []
    site = _load_checked(
        root / "content" / "site.toml", "content/site.toml", SITE_SPEC, _site_errors, problems
    )
    excluded = _load_checked(
        root / "content" / "excluded.toml", "content/excluded.toml", EXCLUDED_SPEC, None, problems
    )
    projects: dict[str, dict[str, Any]] = {}
    folder = root / "content" / "projects"
    if not folder.is_dir():
        problems.append(Problem(RULE, "content/projects", "folder is missing"))
    for path in sorted(folder.glob("*.toml")) if folder.is_dir() else []:
        rel = f"content/projects/{path.name}"
        if not SLUG_RE.fullmatch(path.stem):
            message = "slug (file stem) must be lower-case letters, digits, dashes"
            problems.append(Problem(RULE, rel, message))
            continue
        if path.stem == RESERVED_SLUG:
            message = f"slug '{RESERVED_SLUG}' is reserved: projects/index.html is the project list"
            problems.append(Problem(RULE, rel, message))
            continue
        projects[path.stem] = _load_checked(path, rel, PROJECT_SPEC, _tier_errors, problems)
    problems.extend(rank_problems(projects))
    problems.extend(private_problems(site, projects))
    data = {"site": site, "projects": projects, "excluded": excluded.get("repo", [])}
    return data, problems


def private_problems(site: dict[str, Any], projects: dict[str, Any]) -> list[Problem]:
    """A private project's slug names one page, so no other project may use it."""
    entries = site.get("private")
    seen = set(projects) | {RESERVED_SLUG}
    problems = []
    for entry in entries if isinstance(entries, list) else []:
        slug = entry.get("slug") if isinstance(entry, dict) else None
        if not isinstance(slug, str):
            continue  # reported by the table check
        if slug in seen:
            message = f"private slug '{slug}' is already used by another project page"
            problems.append(Problem(RULE, "content/site.toml", message))
        seen.add(slug)
    return problems


def _ranked_claims(projects: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    for slug in sorted(projects):
        claims = projects[slug].get("claim")
        for claim in claims if isinstance(claims, list) else []:
            if isinstance(claim, dict) and _is_int(claim.get("rank")):
                yield slug, claim


def rank_problems(projects: dict[str, Any]) -> list[Problem]:
    """Only enforced claims carry a rank, and each rank is used by one claim site-wide."""
    problems: list[Problem] = []
    owners: dict[int, list[str]] = {}
    for slug, claim in _ranked_claims(projects):
        file = project_file(slug)
        if claim.get("status") not in STATUSES:
            continue  # the bad status is reported already
        if claim.get("status") != "enforced":
            message = f"claim '{claim.get('id')}' has a rank but is not enforced"
            problems.append(Problem(RULE, file, message))
            continue
        owners.setdefault(claim["rank"], []).append(file)
    for rank, files in sorted(owners.items()):
        if len(files) > 1:
            message = f"rank {rank} is used by more than one claim: {', '.join(files)}"
            problems.append(Problem(RULE, files[0], message))
    return problems


def project_file(slug: str) -> str:
    return f"content/projects/{slug}.toml"


def _strings(file: str, field: str, value: Any) -> Iterator[tuple[str, str, str]]:
    """Yield value as prose when it is a string, or each string item when it is a list."""
    if isinstance(value, str):
        yield file, field, value
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, str):
                yield file, f"{field}[{index}]", item


def _method_prose(value: Any) -> Iterator[tuple[str, str, str]]:
    """Yield copy.method[i].term and .text for each well-formed method entry."""
    for index, entry in enumerate(value if isinstance(value, list) else []):
        if isinstance(entry, dict):
            for key in ("term", "text"):
                field = f"copy.method[{index}].{key}"
                yield from _strings("content/site.toml", field, entry.get(key))


def _site_prose(site: Any) -> Iterator[tuple[str, str, str]]:
    if not isinstance(site, dict):
        return
    person = site.get("person")
    if isinstance(person, dict):
        yield from _strings("content/site.toml", "person.field", person.get("field"))
        yield from _strings("content/site.toml", "person.focus", person.get("focus"))
    for table in ("copy", "headings", "expertise"):
        values = site.get(table)
        if isinstance(values, dict):
            for key, value in sorted(values.items()):
                if (table, key) == ("copy", "method"):
                    yield from _method_prose(value)
                    continue
                yield from _strings("content/site.toml", f"{table}.{key}", value)
    for table in ("leadership", "risk", "private"):
        entries = site.get(table)
        for index, entry in enumerate(entries if isinstance(entries, list) else []):
            for key, value in sorted(entry.items()) if isinstance(entry, dict) else []:
                yield from _strings("content/site.toml", f"{table}[{index}].{key}", value)


def _project_prose(slug: str, project: Any) -> Iterator[tuple[str, str, str]]:
    if not isinstance(project, dict):
        return
    file = project_file(slug)
    for key in (
        "summary", "discipline", "page_title", "description", "upstream_ref", "problem", "why",
        "built", "known_limits",
    ):  # fmt: skip
        yield from _strings(file, key, project.get(key))
    headings = project.get("headings")
    if isinstance(headings, dict):
        for key, value in sorted(headings.items()):
            yield from _strings(file, f"headings.{key}", value)
    claims = project.get("claim")
    for index, claim in enumerate(claims if isinstance(claims, list) else []):
        if isinstance(claim, dict):
            for key in ("text", "brief", "scope", "verify"):
                yield from _strings(file, f"claim[{index}].{key}", claim.get(key))


def prose_fields(site: Any, projects: Any) -> Iterator[tuple[str, str, str]]:
    """Yield (file, field_path, text) for every string prose field, site first, then by slug.

    Tolerates schema-invalid data: wrong-typed values are skipped (SCHEMA reports them).
    """
    yield from _site_prose(site)
    if isinstance(projects, dict):
        for slug in sorted(projects):
            yield from _project_prose(slug, projects[slug])

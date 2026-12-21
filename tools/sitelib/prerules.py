"""Pre-build content rules: TOKEN, BARE-NUMBER, AUTHORSHIP, CLAIM-*, KNOWN-LIMITS,
DESCRIPTION-LENGTH.

Each function takes already-loaded content (and facts where needed) and returns a list of
Problem records. They tolerate schema-invalid data: wrong-typed values are skipped, because
SCHEMA reports them.
"""

import re
from typing import Any

from sitelib import content, markup, render, tokens
from sitelib.problems import Problem

UNITS = (
    "baud", "bit", "bits", "byte", "bytes", "KB", "KiB", "MB", "MiB", "GB", "ms", "s",
    "seconds", "minute", "minutes", "hour", "hours", "day", "days", "digits", "px",
)  # fmt: skip
PREFIXES = ("port", "uid", "HTTP", "v")
YEAR_RANGE = range(1990, 2100)
SMALLEST_BARE = 10
MAX_DESCRIPTION = 160

_WORD_UNITS = "|".join(sorted((re.escape(u) for u in UNITS), key=len, reverse=True))
_UNIT_AFTER = re.compile(rf"[ \-]?(?:(?:{_WORD_UNITS})(?![A-Za-z0-9_])|%)", re.IGNORECASE)
_PREFIX_BEFORE = re.compile(
    r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(p) for p in PREFIXES) + r")[ \-]?$",
    re.IGNORECASE,
)
_NIST_FAMILIES = "AC|AT|AU|CA|CM|CP|IA|IR|MA|MP|PE|PL|PM|PS|PT|RA|SA|SC|SI|SR"
_NIST_CONTROL_BEFORE = re.compile(rf"(?<![A-Za-z0-9_])(?:{_NIST_FAMILIES})-$")
_CWE_BEFORE = re.compile(r"CWE-$", re.IGNORECASE)
_MALFORMED_TOKEN = re.compile(r"\{n:")
_CODE_SPAN = re.compile(r"`[^`]+`")
_LINK_URL = re.compile(r"(?<=\])\([^)\s]*\)")
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])(?:(?P<date>\d{4}-\d{2}-\d{2})|(?P<nist>800-\d{2,3})"
    r"|(?P<num>\d+(?:[.,]\d+)*))"
)
_SOLE_AUTHORSHIP = re.compile(
    r"\b(?:hand[- ]?written|every line|single[- ]handedly|I review every|entirely by me)\b",
    re.IGNORECASE,
)
_NEEDS = {"advisory": "scope", "intent": "scope", "unverified": "verify"}


def _blank(text: str, pattern: re.Pattern[str]) -> str:
    """Replace each match with spaces of equal length so offsets and word breaks survive."""
    return pattern.sub(lambda m: " " * len(m.group(0)), text)


def _strip_exempt(text: str) -> str:
    text = _blank(text, _CODE_SPAN)
    text = _blank(text, _LINK_URL)
    return _blank(text, tokens.TOKEN_RE)


def _bare_value(match: re.Match[str], text: str) -> str | None:
    """Return the offending number text, or None when the number is allowed."""
    raw = match.group("num")
    if raw is None or "." in raw:
        return None  # dates, 800-53 and versions or decimals are allowed
    digits = raw.replace(",", "")
    value = int(digits)
    if value < SMALLEST_BARE:
        return None
    if "," not in raw and value in YEAR_RANGE:
        return None
    if _UNIT_AFTER.match(text, match.end()):
        return None
    before = text[: match.start()]
    if _CWE_BEFORE.search(before) or _NIST_CONTROL_BEFORE.search(before):
        return None
    if _PREFIX_BEFORE.search(before):
        return None
    return raw


def bare_numbers(text: str) -> list[str]:
    """Return each integer of 10 or more in text that is not inside a token or otherwise allowed."""
    stripped = _strip_exempt(text)
    found = (_bare_value(m, stripped) for m in _NUMBER.finditer(stripped))
    return [value for value in found if value is not None]


def check_bare_numbers(site: Any, projects: Any) -> list[Problem]:
    problems: list[Problem] = []
    for file, field, text in content.prose_fields(site, projects):
        for number in bare_numbers(text):
            message = f"{field}: bare number {number}; use a {{n:...}} token or a code span"
            problems.append(Problem("BARE-NUMBER", file, message))
    return problems


def check_tokens(site: Any, projects: Any, facts: dict[str, Any]) -> list[Problem]:
    resolver = tokens.make_resolver(facts)
    problems: list[Problem] = []
    for file, field, text in content.prose_fields(site, projects):
        _, found = markup.render_prose(text, resolver, file)
        problems.extend(
            Problem("TOKEN", p.file, f"{field}: {p.message}") for p in found if p.rule == "TOKEN"
        )
        if _MALFORMED_TOKEN.search(_strip_exempt(text)):
            message = f"{field}: malformed {{n:...}} token"
            problems.append(Problem("TOKEN", file, message))
    return problems


def check_authorship(site: Any, projects: Any) -> list[Problem]:
    problems: list[Problem] = []
    for file, field, text in content.prose_fields(site, projects):
        for match in _SOLE_AUTHORSHIP.finditer(text):
            message = f"{field}: sole-authorship wording '{match.group(0)}'"
            problems.append(Problem("AUTHORSHIP", file, message))
    return problems


def _claims(projects: Any) -> list[tuple[str, str, dict[str, Any], dict[str, Any]]]:
    """Return (slug, repo, project, claim) for every well-formed claim table."""
    found = []
    for slug in sorted(projects if isinstance(projects, dict) else {}):
        project = projects[slug]
        claims = project.get("claim") if isinstance(project, dict) else None
        for claim in claims if isinstance(claims, list) else []:
            if isinstance(claim, dict):
                found.append((slug, str(project.get("repo")), project, claim))
    return found


def _anchor_stale(claim: dict[str, Any], part: str, anchors: dict[str, Any]) -> bool:
    anchor = anchors.get(f"{claim.get('id')}.{part}")
    path = claim[part].get("path")
    return isinstance(anchor, dict) and isinstance(path, str) and anchor.get("path") != path


def _enforced_problems(claim: dict[str, Any], anchors: Any) -> list[str]:
    cid = claim.get("id")
    errors = []
    for part in ("code", "test"):
        if not isinstance(claim.get(part), dict):
            errors.append(f"claim '{cid}' is enforced but has no {part}")
        elif not isinstance(anchors, dict) or f"{cid}.{part}" not in anchors:
            errors.append(f"claim '{cid}' {part} anchor is not resolved in facts.json")
        elif _anchor_stale(claim, part, anchors):
            errors.append(f"claim '{cid}' {part} anchor in facts.json is for a different path")
    return errors


def check_claim_enforced(projects: Any, facts: dict[str, Any]) -> list[Problem]:
    repos = facts.get("repos")
    problems: list[Problem] = []
    for slug, repo, _project, claim in _claims(projects):
        if claim.get("status") != "enforced":
            continue
        file = content.project_file(slug)
        facts_repo = repos.get(repo) if isinstance(repos, dict) else None
        if not isinstance(facts_repo, dict):
            facts_repo = {}
        for message in _enforced_problems(claim, facts_repo.get("anchors")):
            problems.append(Problem("CLAIM-ENFORCED", file, message))
    return problems


def check_claim_scope(projects: Any) -> list[Problem]:
    problems: list[Problem] = []
    for slug, _repo, _project, claim in _claims(projects):
        key = _NEEDS.get(str(claim.get("status")))
        value = claim.get(key) if key else None
        if key and not (isinstance(value, str) and value.strip()):
            message = f"claim '{claim.get('id')}' is {claim['status']} and needs {key}"
            problems.append(Problem("CLAIM-SCOPE", content.project_file(slug), message))
    return problems


def check_risk_links(site: Any, projects: Any) -> list[Problem]:
    """Each risk row names a shown project and, when it names a claim, one of its claims.

    A row without a claim links to the known limits on the project's page, so that project
    must be featured.
    """
    rows = site.get("risk") if isinstance(site, dict) else None
    known = projects if isinstance(projects, dict) else {}
    problems = []
    for index, row in enumerate(rows if isinstance(rows, list) else []):
        row = row if isinstance(row, dict) else {}
        slug, claim = row.get("project"), row.get("claim")
        if not isinstance(slug, str) or not isinstance(claim, (str, type(None))):
            continue  # reported by SCHEMA
        project = known.get(slug)
        ids = [c.get("id") for _s, _r, _p, c in _claims({slug: project} if project else {})]
        if not isinstance(project, dict):
            message = f"risk[{index}] names project '{slug}', which is not shown"
        elif claim is not None and claim not in ids:
            message = f"risk[{index}] names claim '{claim}', which '{slug}' does not have"
        elif claim is None and project.get("tier") != "featured":
            message = f"risk[{index}] needs a claim, because '{slug}' has no page of its own"
        else:
            continue
        problems.append(Problem("RISK-LINK", "content/site.toml", message))
    return problems


def check_known_limits(projects: Any) -> list[Problem]:
    problems: list[Problem] = []
    for slug in sorted(projects if isinstance(projects, dict) else {}):
        project = projects[slug]
        if not isinstance(project, dict) or project.get("tier") != "featured":
            continue
        limits = project.get("known_limits")
        if limits is not None and not isinstance(limits, list):
            continue  # wrong type is a SCHEMA problem
        if not any(isinstance(item, str) and item.strip() for item in limits or []):
            message = "featured project needs a non-empty known_limits"
            problems.append(Problem("KNOWN-LIMITS", content.project_file(slug), message))
    return problems


def _description_problems(file: str, field: str, text: object) -> list[Problem]:
    if isinstance(text, str) and len(text) > MAX_DESCRIPTION:
        message = f"{field}: description is {len(text)} characters; the limit is {MAX_DESCRIPTION}"
        return [Problem("DESCRIPTION-LENGTH", file, message)]
    return []


def check_description_length(site: Any, projects: Any) -> list[Problem]:
    """Report any effective meta description over MAX_DESCRIPTION characters.

    Covers copy.home_description when set, the /projects/ description the renderer builds,
    each private project's description,
    and each featured or promotable project's description, or its summary when it has
    none (the length
    of the source text, before any token is resolved).
    """
    problems: list[Problem] = []
    site = site if isinstance(site, dict) else {}
    projects = projects if isinstance(projects, dict) else {}
    copy = site.get("copy")
    if isinstance(copy, dict):
        problems += _description_problems(
            "content/site.toml", "copy.home_description", copy.get("home_description")
        )
    private = site.get("private")
    for index, entry in enumerate(private if isinstance(private, list) else []):
        text = entry.get("description") if isinstance(entry, dict) else None
        field = f"private[{index}].description"
        problems += _description_problems("content/site.toml", field, text)
    person = site.get("person")
    name = person.get("name") if isinstance(person, dict) else None
    clean = {s: p for s, p in projects.items() if isinstance(p, dict)}
    if isinstance(name, str):
        text = render.projects_index_description(name, clean)
        problems += _description_problems("content/site.toml", "projects page", text)
    for slug in sorted(clean):
        project = clean[slug]
        if project.get("tier") != "featured" and "promote" not in project:
            continue
        key = "description" if project.get("description") else "summary"
        problems += _description_problems(
            content.project_file(slug), f"{key} (meta description)", project.get(key)
        )
    return problems

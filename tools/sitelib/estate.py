"""Pre-build rules that compare content with facts: COMPLETE, LINK, DIAGRAM, IMAGE-HASH.

Like prerules, every function takes already-loaded content and facts, returns a list of
Problem records, and skips wrong-typed values because SCHEMA reports them.
"""

import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import unquote, urlsplit

from sitelib import content, markup, tokens
from sitelib.problems import Problem

GITHUB_OWNER = "trooperthorn"
SERIAL_PACKAGES = frozenset({"serialx", "pyserial"})
BLE_DEPENDENCY = "bluetooth_adapters"
_CODE_SPAN = re.compile(r"`[^`]+`")
_LINK_URL = re.compile(r"\[[^\]]+\]\((?P<url>[^)\s]+)\)")
_REQUIREMENT_NAME = re.compile(r"[A-Za-z0-9_.\-]+")
_PATH_BLOBS = ("blob", "tree")


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _shown(projects: Any) -> dict[str, str]:
    """Map each shown repository name to the slug of the first project that shows it."""
    shown: dict[str, str] = {}
    for slug in sorted(projects if isinstance(projects, dict) else {}):
        project = projects[slug]
        repo = project.get("repo") if isinstance(project, dict) else None
        if isinstance(repo, str):
            shown.setdefault(repo, slug)
    return shown


def _excluded(excluded: Any) -> list[str]:
    names = (item.get("name") for item in _dicts(excluded))
    return [name for name in names if isinstance(name, str)]


def _string_list(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _unpublished_self(site: Any, excluded: Any) -> set[str]:
    """The site's own repository when excluded.toml lists it with reason 'self'."""
    person = site.get("person") if isinstance(site, dict) else None
    repo = person.get("site_repo") if isinstance(person, dict) else None
    listed = any(
        item.get("name") == repo and item.get("reason") == "self" for item in _dicts(excluded)
    )
    return {repo} if isinstance(repo, str) and listed else set()


def check_complete(
    site: Any, projects: Any, excluded: Any, facts: dict[str, Any]
) -> list[Problem]:
    """Every public repository is shown or excluded, never both; excluded must be public.

    The site's own repository may be excluded as 'self' before its first publish.
    """
    public = set(_string_list(facts.get("public_repos")))
    shown, hidden = _shown(projects), _excluded(excluded)
    file = "content/excluded.toml"
    problems = [
        Problem("COMPLETE", file, f"public repository '{repo}' is neither shown nor excluded")
        for repo in sorted(public - set(shown) - set(hidden))
    ]
    for repo in sorted(set(hidden) & set(shown)):
        message = f"repository '{repo}' is both shown and excluded"
        problems.append(Problem("COMPLETE", file, message))
    for repo in sorted(set(hidden) - public - _unpublished_self(site, excluded)):
        message = f"excluded repository '{repo}' is not in public_repos"
        problems.append(Problem("COMPLETE", file, message))
    for repo, slug in sorted(shown.items()):
        if repo not in public:
            message = f"shown repository '{repo}' is not in public_repos"
            problems.append(Problem("COMPLETE", content.project_file(slug), message))
    return problems


def _repo_facts(facts: dict[str, Any], repo: str) -> dict[str, Any] | None:
    repos = facts.get("repos")
    found = repos.get(repo) if isinstance(repos, dict) else None
    return found if isinstance(found, dict) else None


def _hygiene_hit(repo_facts: dict[str, Any], path: str) -> bool:
    for finding in _dicts(repo_facts.get("hygiene")):
        found = finding.get("path")
        if isinstance(found, str) and (found == path or found.startswith(path.rstrip("/") + "/")):
            return True
    return False


def _path_problem(repo_facts: dict[str, Any], path: str, known_only: bool) -> str | None:
    """Return why path cannot be linked, or None. known_only skips paths facts never checked."""
    paths = repo_facts.get("paths")
    exists = paths.get(path) if isinstance(paths, dict) else None
    if exists is False or (exists is None and not known_only):
        return f"path '{path}' is missing at the pinned commit"
    if _hygiene_hit(repo_facts, path):
        return f"path '{path}' has a hygiene finding"
    return None


def _referenced_paths(project: dict[str, Any]) -> Iterator[str]:
    for key in ("docs", "decisions"):
        for item in _dicts(project.get(key)):
            if isinstance(item.get("path"), str):
                yield item["path"]
    for claim in _dicts(project.get("claim")):
        for part in ("code", "test"):
            ref = claim.get(part)
            if isinstance(ref, dict) and isinstance(ref.get("path"), str):
                yield ref["path"]
    for image in _dicts(project.get("image")):
        if isinstance(image.get("path"), str):
            yield image["path"]


def _anchor_problems(project: dict[str, Any], repo_facts: dict[str, Any]) -> Iterator[str]:
    """Decision anchors that are not among the collected headings of the linked file."""
    headings = repo_facts.get("headings")
    for item in _dicts(project.get("decisions")):
        path, anchor = item.get("path"), item.get("anchor")
        if not isinstance(path, str) or not isinstance(anchor, str) or not anchor:
            continue
        if _path_problem(repo_facts, path, known_only=False):
            continue  # reported as a path problem already
        found = headings.get(path) if isinstance(headings, dict) else None
        if not isinstance(found, list) or anchor not in found:
            yield f"decision anchor '{anchor}' is not a heading in '{path}' at the pinned commit"


def check_link_paths(projects: Any, facts: dict[str, Any]) -> list[Problem]:
    """Each docs, decisions, claim and image path exists at the pinned SHA and is clean."""
    problems: list[Problem] = []
    for slug in sorted(projects if isinstance(projects, dict) else {}):
        project = projects[slug]
        repo = project.get("repo") if isinstance(project, dict) else None
        repo_facts = _repo_facts(facts, repo) if isinstance(repo, str) else None
        if repo_facts is None:
            continue
        for path in sorted(set(_referenced_paths(project))):
            reason = _path_problem(repo_facts, path, known_only=False)
            if reason:
                problems.append(Problem("LINK", content.project_file(slug), reason))
        for reason in _anchor_problems(project, repo_facts):
            problems.append(Problem("LINK", content.project_file(slug), reason))
    return problems


def _github_target(url: str) -> tuple[str, str | None] | None:
    """Return (repo, path or None) for a github.com link into the owner's repositories."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != markup.GITHUB_HOST:
        return None
    segments = [unquote(seg) for seg in parts.path.split("/")[1:] if seg]
    if len(segments) < 2 or segments[0] != GITHUB_OWNER:
        return None
    if len(segments) >= 5 and segments[2] in _PATH_BLOBS:
        return segments[1], "/".join(segments[4:])
    return segments[1], None


def _link_urls(text: str) -> list[str]:
    stripped = _CODE_SPAN.sub(lambda m: " " * len(m.group(0)), text)
    return [m.group("url") for m in _LINK_URL.finditer(stripped)]


def _prose_link_problem(url: str, hidden: set[str], facts: dict[str, Any]) -> str | None:
    target = _github_target(url)
    if target is None:
        return None
    repo, path = target
    if repo.lower() in hidden:
        return f"link targets excluded repository '{repo}': {url}"
    repo_facts = _repo_facts(facts, repo)
    if path is None or repo_facts is None:
        return None
    reason = _path_problem(repo_facts, path, known_only=True)
    return f"{reason}: {url}" if reason else None


def check_link_prose(
    site: Any, projects: Any, excluded: Any, facts: dict[str, Any]
) -> list[Problem]:
    """Markup links use allowlisted hosts and do not point at excluded repos or bad paths."""
    resolver = tokens.make_resolver(facts)
    hidden = {name.lower() for name in _excluded(excluded)}
    problems: list[Problem] = []
    for file, field, text in content.prose_fields(site, projects):
        _, found = markup.render_prose(text, resolver, file)
        problems.extend(
            Problem("LINK", p.file, f"{field}: {p.message}") for p in found if p.rule == "LINK"
        )
        for url in _link_urls(text):
            reason = _prose_link_problem(url, hidden, facts)
            if reason:
                problems.append(Problem("LINK", file, f"{field}: {reason}"))
    return problems


def check_link(
    site: Any, projects: Any, excluded: Any, facts: dict[str, Any]
) -> list[Problem]:
    return check_link_paths(projects, facts) + check_link_prose(site, projects, excluded, facts)


def _transport_kinds(project: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Return (every transport kind, kinds of edges that are not aux)."""
    allkinds: set[str] = set()
    main: set[str] = set()
    for edge in _dicts(project.get("transports")):
        kind = edge.get("kind")
        if isinstance(kind, str):
            allkinds.add(kind)
            if edge.get("aux") is not True:
                main.add(kind)
    return allkinds, main


def _requirement_names(manifest: dict[str, Any]) -> set[str]:
    names = set()
    for item in _string_list(manifest.get("requirements")):
        match = _REQUIREMENT_NAME.match(item.strip())
        if match:
            names.add(match.group(0).lower().replace("_", "-"))
    return names


def _diagram_messages(project: dict[str, Any], manifest: dict[str, Any]) -> list[str]:
    allkinds, main = _transport_kinds(project)
    iot = manifest.get("iot_class")
    messages = []
    if isinstance(iot, str) and iot.startswith("cloud_") and "cloud_https" not in allkinds:
        messages.append(f"iot_class {iot} needs a cloud_https transport")
    if isinstance(iot, str) and iot.startswith("local_") and "cloud_https" in main:
        messages.append(f"iot_class {iot} has a cloud_https transport that is not marked aux")
    if _requirement_names(manifest) & SERIAL_PACKAGES and "serial" not in allkinds:
        messages.append("requirements include a serial library but there is no serial transport")
    if BLE_DEPENDENCY in _string_list(manifest.get("dependencies")) and "ble" not in allkinds:
        messages.append(f"dependencies include {BLE_DEPENDENCY} but there is no ble transport")
    return messages


def check_diagram(projects: Any, facts: dict[str, Any]) -> list[Problem]:
    """Transports in content agree with the integration manifest in facts."""
    problems: list[Problem] = []
    for slug in sorted(projects if isinstance(projects, dict) else {}):
        project = projects[slug]
        if not isinstance(project, dict) or project.get("kind") != "integration":
            continue
        repo_facts = _repo_facts(facts, str(project.get("repo")))
        manifest = repo_facts.get("manifest") if repo_facts else None
        if not isinstance(manifest, dict):
            continue
        file = content.project_file(slug)
        problems.extend(Problem("DIAGRAM", file, m) for m in _diagram_messages(project, manifest))
    return problems


def check_image_hash(projects: Any, facts: dict[str, Any]) -> list[Problem]:
    """Each image sha256 in content equals the hash collected into facts."""
    problems: list[Problem] = []
    for slug in sorted(projects if isinstance(projects, dict) else {}):
        project = projects[slug]
        repo = project.get("repo") if isinstance(project, dict) else None
        repo_facts = _repo_facts(facts, repo) if isinstance(repo, str) else None
        if repo_facts is None:
            continue
        images = repo_facts.get("images")
        for image in _dicts(project.get("image")):
            path, digest = image.get("path"), image.get("sha256")
            if not isinstance(path, str) or not isinstance(digest, str):
                continue
            actual = images.get(path) if isinstance(images, dict) else None
            if actual is None:
                message = f"image '{path}' has no hash in facts.json"
            elif str(actual).lower() != digest.lower():
                message = f"image '{path}' sha256 does not match facts.json"
            else:
                continue
            problems.append(Problem("IMAGE-HASH", content.project_file(slug), message))
    return problems

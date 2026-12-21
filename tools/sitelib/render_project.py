"""Project pages and the claim list items shared with the security register."""

from typing import Any

from sitelib import content
from sitelib.render import (
    MATRIX_COLUMNS,
    ORIGIN_LABELS,
    Context,
    Project,
    blob_url,
    claim_anchor,
    collected_date,
    esc,
    is_count,
    link,
    num,
    page,
    plain,
    repo_facts,
    repo_url,
    section,
    status_html,
    toc_html,
)

EVIDENCE_HEADING = "Every count comes from the repository at the pinned commit"
IMAGES_HEADING = "Screenshots are reviewed before they are published"
CREDIT_HEADING = "Other copyright holders are credited here"
CODE_HEADING = "The repository and its linked documents are public"


def as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def wbr_path(path: object) -> str:
    """An escaped path with a line-break opportunity after each slash."""
    return esc(path).replace("/", "/<wbr>")


def evidence_dd(ctx: Context, project: Project, claim: dict[str, Any], kind: str) -> str:
    """The <dd> for a claim's 'code' or 'test' evidence: a link, an unresolved path or none."""
    given = as_dict(claim.get(kind))
    if not given:
        return '<dd class="none">none</dd>'
    anchor = as_dict(as_dict(repo_facts(ctx, project).get("anchors")).get(f"{claim['id']}.{kind}"))
    path = wbr_path(given["path"])
    if not anchor:
        return f"<dd><code>{path}</code> (not resolved)</dd>"
    start, end = anchor.get("start"), anchor.get("end")
    lines = f"#L{start}" if start == end else f"#L{start}-L{end}"
    text = f"<code>{path}{esc(lines if is_count(start) else '')}</code>"
    return f"<dd>{link(anchor.get('url'), text)}</dd>"


def scope_line(ctx: Context, slug: str, project: Project) -> str:
    """The project and pinned short sha a claim was checked at, for the security register."""
    title = esc(project["title"])
    if project.get("tier") == "featured":
        title = f'<a href="/projects/{esc(slug)}.html">{title}</a>'
    sha = repo_facts(ctx, project).get("sha")
    if not isinstance(sha, str) or not sha:
        return f'<p class="evidence-scope">{title}</p>'
    return f'<p class="evidence-scope">{title} at <code>{esc(sha[:7])}</code></p>'


def claim_item(
    ctx: Context,
    slug: str,
    project: Project,
    claim: dict[str, Any],
    scope: bool = False,
) -> str:
    """One ledger row: status and text, scope or verify notes, then the evidence rail.

    The rail is one div holding the evidence list; with scope=True (the security
    register) it starts with the project line.
    """
    file = content.project_file(slug)
    parts = [
        f'<li class="claim" id="{esc(claim_anchor(slug, claim["id"]))}">',
        f'<p class="claim-text">{status_html(claim["status"])} '
        f'{ctx.prose(claim["text"], file)}</p>',
    ]
    for key, label in (("scope", "Scope"), ("verify", "How it would be verified")):
        if claim.get(key):
            parts.append(f'<p class="note">{label}: {ctx.prose(claim[key], file)}</p>')
    rail = ['<div class="evidence-rail">']
    if scope:
        rail.append(scope_line(ctx, slug, project))
    rail.append(
        '<dl class="evidence">'
        f"<dt>Code</dt>{evidence_dd(ctx, project, claim, 'code')}"
        f"<dt>Test</dt>{evidence_dd(ctx, project, claim, 'test')}</dl>"
    )
    rail.append("</div>")
    parts.append("\n".join(rail))
    return "\n".join(parts) + "\n</li>"


def release_line(ctx: Context, project: Project) -> str:
    release = as_dict(repo_facts(ctx, project).get("release"))
    tag = release.get("tag")
    if not isinstance(tag, str) or not tag:
        return "No release"
    url = f"{repo_url(ctx, project)}/releases/tag/{tag}"
    return link(url, f"<code>{esc(tag)}</code>")


def fork_line(ctx: Context, slug: str, project: Project) -> tuple[str, str]:
    """The (label, html) pair describing what the project was derived from."""
    fork = as_dict(repo_facts(ctx, project).get("fork"))
    if fork:
        stat = as_dict(fork.get("shortstat"))
        text = (
            f"{esc(fork.get('parent', 'its parent'))}: {num(fork.get('ahead'))} commits ahead, "
            f"{num(fork.get('behind'))} behind; {num(stat.get('files'))} files changed, "
            f"{num(stat.get('insertions'))} insertions, {num(stat.get('deletions'))} deletions"
        )
        return "Fork of", text
    if project.get("upstream_ref"):
        return "Derived from", ctx.prose(project["upstream_ref"], content.project_file(slug))
    return "", ""


def header_html(ctx: Context, slug: str, project: Project) -> str:
    facts = repo_facts(ctx, project)
    pairs = [
        ("Origin", esc(ORIGIN_LABELS.get(project["origin"], project["origin"]))),
        ("Repository", link(repo_url(ctx, project), f"<code>{esc(project['repo'])}</code>")),
        ("Release", release_line(ctx, project)),
    ]
    sha = facts.get("sha")
    if isinstance(sha, str) and sha:
        url = f"{repo_url(ctx, project)}/commit/{sha}"
        pairs.append(("Pinned commit", link(url, f"<code>{esc(sha[:7])}</code>")))
    pairs.append(("Facts collected", esc(collected_date(ctx))))
    label, text = fork_line(ctx, slug, project)
    if label:
        pairs.append((label, text))
    items = "".join(
        f'<dt>{k}</dt><dd class="derived">{v}</dd>'
        if k == "Derived from"
        else f"<dt>{k}</dt><dd>{v}</dd>"
        for k, v in pairs
    )
    summary = ctx.prose(project["summary"], content.project_file(slug))
    return (
        f'<header class="project-head">\n<div class="head-text">\n'
        f'<p class="crumb"><a href="/#work">Selected work</a></p>\n'
        f'<h1 id="top">{esc(project["title"])}</h1>\n<p>{summary}</p>\n</div>\n'
        f'<dl class="scope">{items}</dl>\n</header>'
    )


def project_heading(ctx: Context, slug: str, project: Project, key: str, default: str) -> str:
    return ctx.heading(project.get("headings"), key, default, content.project_file(slug))


def text_section(
    ctx: Context, slug: str, heading: str, items: list[str] | str, ident: str, kicker: str = ""
) -> str:
    file = content.project_file(slug)
    if isinstance(items, str):
        inner = f"<p>{ctx.prose(items, file)}</p>"
    else:
        inner = "<ul>" + "".join(f"<li>{ctx.prose(i, file)}</li>" for i in items) + "</ul>"
    return section(ident, heading, inner, kicker)


def claims_section(ctx: Context, slug: str, project: Project) -> str:
    claims = project.get("claim", [])
    if not claims:
        return ""
    items = "\n".join(claim_item(ctx, slug, project, c) for c in claims)
    inner = f'<ul class="claims">\n{items}\n</ul>'
    heading = project_heading(ctx, slug, project, "claims", "Security claims")
    return section("claims", heading, inner, "Claims", wide=True)


def tests_line(facts: dict[str, Any]) -> str:
    tests = as_dict(facts.get("tests"))
    if not is_count(tests.get("functions")):
        return "No tests were counted."
    text = f"{num(tests['functions'])} test functions"
    if is_count(tests.get("files")):
        text += f" in {num(tests['files'])} files"
    if tests.get("method"):
        text += f", counted by {esc(tests['method'])}"
    if is_count(tests.get("fork_added_functions")):
        text += f"; {num(tests['fork_added_functions'])} added by this fork"
    return text + "."


def quality_line(facts: dict[str, Any]) -> str:
    quality = as_dict(facts.get("quality"))
    if not quality:
        return "Not declared."
    names = ("done", "exempt", "todo")
    return ", ".join(f"{num(quality.get(n, 0))} {n}" for n in names) + "."


def controls_line(facts: dict[str, Any]) -> str:
    controls = as_dict(facts.get("controls"))
    present = [label for key, label in MATRIX_COLUMNS if controls.get(key) is True]
    return esc(", ".join(present)) if present else "None detected."


def authorship_line(facts: dict[str, Any]) -> str:
    commits = as_dict(facts.get("commits"))
    if not is_count(commits.get("total")):
        return ""
    names = (
        ("owner", "by the owner"), ("agent_authored", "agent-authored"),
        ("agent_coauthored", "agent-coauthored"), ("bot", "bot"),
        ("upstream", "upstream"), ("other", "other"),
    )  # fmt: skip
    parts = [f"{num(commits[k])} {label}" for k, label in names if is_count(commits.get(k))]
    return f"{num(commits['total'])} commits: " + ", ".join(parts) + "."


def release_assets_html(facts: dict[str, Any], repo_ref: str) -> tuple[str, str]:
    """(assets list html, attestation command html) for the release in facts."""
    release = as_dict(facts.get("release"))
    assets = [a for a in release.get("assets", []) if isinstance(a, dict) and a.get("name")]
    if not assets:
        return "No release assets.", ""
    listing = "".join(f"<li><code>{esc(a['name'])}</code></li>" for a in assets)
    command = ""
    if release.get("attested") is True:
        names = [a["name"] for a in assets]
        name = "SHA256SUMS" if "SHA256SUMS" in names else names[0]
        command = (
            f"<pre><code>gh attestation verify {esc(name)} --repo {esc(repo_ref)}</code></pre>"
        )
    return f'<ul class="assets">{listing}</ul>', command


def evidence_html(ctx: Context, slug: str, project: Project) -> str:
    heading = project_heading(ctx, slug, project, "evidence", EVIDENCE_HEADING)
    facts = repo_facts(ctx, project)
    coverage = facts.get("coverage_gate")
    gate = f"{num(coverage)}% minimum" if is_count(coverage) else "None declared."
    assets, command = release_assets_html(
        facts, f"{ctx.site['person']['handle']}/{project['repo']}"
    )
    rows = [
        ("Tests", tests_line(facts)),
        ("Quality scale", quality_line(facts)),
        ("Coverage gate", gate),
        ("Controls", controls_line(facts)),
        ("Release assets", assets),
    ]
    if ctx.site["ai"]["disclosure"] != "off" and authorship_line(facts):
        rows.append(("Commit authorship", authorship_line(facts)))
    items = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows)
    return section("evidence", heading, f'<dl class="spec">{items}</dl>\n{command}', "Evidence")


def decisions_html(ctx: Context, slug: str, project: Project) -> str:
    items = "".join(
        f"<li>{link(blob_url(ctx, project, d['path'], d.get('anchor')), esc(d['label']))}</li>"
        for d in project.get("decisions", [])
    )
    if not items:
        return ""
    heading = project_heading(ctx, slug, project, "decisions", "Decisions")
    return section("decisions", heading, f"<ul>{items}</ul>", "Decisions")


def images_html(project: Project) -> str:
    figures = "".join(
        f'<figure><img src="/images/{esc(project["repo"])}/{esc(i["path"])}" alt="{esc(i["alt"])}">'
        f"<figcaption>{esc(i['alt'])}</figcaption></figure>"
        for i in project.get("image", [])
        if i.get("reviewed") is True
    )
    if not figures:
        return ""
    return section("images", IMAGES_HEADING, figures, "Screenshots")


def credit_html(ctx: Context, project: Project) -> str:
    person = ctx.site["person"]
    own = {person["name"].lower(), person["handle"].lower()}
    holders = [
        h for h in repo_facts(ctx, project).get("license_holders", []) if h.lower() not in own
    ]
    if not holders:
        return ""
    items = "".join(f"<li>{esc(h)}</li>" for h in holders)
    note = "<p>Copyright holders other than the author of this site:</p>"
    return section("credit", CREDIT_HEADING, f"{note}<ul>{items}</ul>", "Credit")


def read_code_html(ctx: Context, project: Project) -> str:
    items = [f"<li>{link(repo_url(ctx, project), 'Repository')}</li>"]
    items += [
        f"<li>{link(blob_url(ctx, project, d['path']), esc(d['label']))}</li>"
        for d in project.get("docs", [])
    ]
    return section("code", CODE_HEADING, "<ul>" + "".join(items) + "</ul>", "Code")


PRIVATE_NOTICE = (
    "This repository is private, so its source, tests and history cannot be opened from here. "
    "Everything on this page is my own description. It carries no claim status and counts toward "
    "no number on this site."
)


def private_page(ctx: Context, entry: dict[str, Any]) -> str:
    """The description page of a private project: no links into it, claims or counts."""
    file = "content/site.toml"
    features = "".join(f"<li>{ctx.prose(item, file)}</li>" for item in entry["features"])
    purpose = ctx.prose(entry["purpose"], file)
    parts = [
        '<header class="project-head">\n<div class="head-text">\n'
        '<p class="crumb"><a href="/#work">Selected work</a></p>\n'
        f'<h1 id="top">{esc(entry["title"])}</h1>\n<p>{ctx.prose(entry["summary"], file)}</p>\n'
        '</div>\n<dl class="scope"><dt>Repository</dt><dd>Private</dd>'
        "<dt>Evidence</dt><dd>None published</dd></dl>\n</header>",
        section("private", "You cannot check this page", f"<p>{PRIVATE_NOTICE}</p>", "Private"),
        section("purpose", "What it is for", f"<p>{purpose}</p>", "Purpose"),
        section("features", "What it does", f"<ul>{features}</ul>", "Features"),
    ]
    path = f"/projects/{entry['slug']}.html"
    return page(ctx, esc(entry["title"]), esc(entry["description"]), path, "\n".join(parts))


def project_page(ctx: Context, slug: str, project: Project) -> str:
    """The full page for one featured project."""
    sections = [
        text_section(
            ctx, slug, project_heading(ctx, slug, project, "problem", "The problem"),
            project["problem"], "problem", "Problem",
        ),
        text_section(
            ctx, slug, project_heading(ctx, slug, project, "built", "What I built"),
            project["built"], "built", "Built",
        ),
        claims_section(ctx, slug, project),
        text_section(
            ctx, slug, project_heading(ctx, slug, project, "limits", "Known limits"),
            project["known_limits"], "limits", "Known limits",
        ),
        evidence_html(ctx, slug, project),
        decisions_html(ctx, slug, project),
        images_html(project),
        credit_html(ctx, project),
        read_code_html(ctx, project),
    ]
    parts = [header_html(ctx, slug, project), toc_html(sections), *sections]
    file = content.project_file(slug)
    if project.get("description"):
        description = esc(project["description"])
    else:
        description = plain(ctx, project["summary"], file)
    title = esc(project.get("page_title") or project["title"])
    path = f"/projects/{slug}.html"
    return page(ctx, title, description, path, "\n".join(p for p in parts if p))

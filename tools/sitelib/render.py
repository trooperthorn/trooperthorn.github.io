"""HTML fragment and page builders. Every value is escaped; prose goes through markup."""

import html
import re
from dataclasses import dataclass, field
from string import Template
from typing import Any
from urllib.parse import quote

from sitelib import assets, content, diagram, icons, markup
from sitelib.problems import Problem
from sitelib.tokens import Resolver

Project = dict[str, Any]

STATUS_INFO = {
    "enforced": (
        "Enforced", "■",
        "A code path refuses or performs the action, and a named test asserts it. "
        "Both resolve at the pinned commit.",
    ),
    "best_effort": (
        "Best effort", "◧", "Enforced where the platform allows; not guaranteed.",
    ),
    "cosmetic": (
        "Cosmetic", "□",
        "Changes only what a UI renders; an API caller can bypass it.",
    ),
    "advisory": ("Advisory", "▲", "Produces findings for a person; never blocks."),
    "intent": (
        "Intent", "◇", "Documented design or analysis that no code enforces.",
    ),
    "unverified": (
        "Unverified", "○", "Implemented or claimed, but untested or not exercised in the "
        "target environment.",
    ),
}  # fmt: skip
CONTROL_FAMILIES = (
    ("access", "Access control"),
    ("audit", "Audit and logging"),
    ("secrets", "Secrets handling"),
    ("input", "Input validation"),
    ("transport", "Transport security"),
    ("supply_chain", "Supply chain"),
)
MATRIX_COLUMNS = (
    ("actions_sha_pinned", "Actions pinned to SHAs"),
    ("dependabot", "Dependabot"),
    ("codeql", "CodeQL"),
    ("bandit", "Bandit"),
    ("grype_gate", "Grype gate"),
    ("sbom", "SBOM"),
    ("attestation", "Attestation"),
    ("security_md", "SECURITY.md"),
)
GROUP_TITLES = (
    ("integrations", "Integrations"),
    ("apps", "Apps"),
    ("cards", "Dashboard cards"),
    ("forks", "Forks"),
    ("analysis", "Analysis and documentation"),
)
ORIGIN_LABELS = {"original": "Original work", "fork": "Fork", "rework": "Rework"}
KIND_LABELS = {
    "integration": "Integration", "app": "App", "card": "Dashboard card",
    "analysis": "Analysis", "docs": "Documentation",
}  # fmt: skip
NAV = (
    ("Experience", "/#about"),
    ("Work", "/#work"),
    ("Projects", "/projects/"),
    ("Security", "/security.html"),
    ("Method", "/method.html"),
    ("Contact", "/#contact"),
)
PRINT_NOTE = '<p class="note print-hide">This page prints as a resume from your browser.</p>'
TOP_CLAIMS = 5
THREAT_MODEL = "threat model"


@dataclass
class Context:
    """Everything a page builder needs. problems collects prose problems as pages render."""

    site: dict[str, Any]
    projects: dict[str, Project]
    excluded: list[dict[str, Any]]
    facts: dict[str, Any]
    resolver: Resolver
    template: Template
    problems: list[Problem] = field(default_factory=list)
    share_size: tuple[int, int] | None = None  # (width, height) of static/og-card.png, if built

    def prose(self, text: str, file: str) -> str:
        rendered, found = markup.render_prose(text, self.resolver, file)
        self.problems.extend(found)
        return rendered

    def heading(self, headings: object, key: str, default: str, file: str) -> str:
        """The content heading for key as prose HTML, otherwise the default label."""
        text = headings.get(key) if isinstance(headings, dict) else None
        return self.prose(text, file) if isinstance(text, str) and text else default

    def site_heading(self, key: str, default: str) -> str:
        return self.heading(self.site.get("headings"), key, default, "content/site.toml")


# ----- small helpers -------------------------------------------------------------------


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def num(value: object) -> str:
    """A number in the site's number span; anything that is not an integer is escaped text."""
    if isinstance(value, int) and not isinstance(value, bool):
        return f'<span class="num">{markup.format_number(value)}</span>'
    return esc(value)


def plain(ctx: Context, text: str, file: str) -> str:
    """Prose reduced to escaped plain text, for attributes such as the meta description."""
    stripped = re.sub(r"<[^>]+>", "", ctx.prose(text, file))
    return esc(html.unescape(stripped))


def safe_url(url: object) -> str | None:
    """The url when it is an allowlisted https URL without whitespace or control characters."""
    if not isinstance(url, str) or not url.startswith("https://") or not markup.link_allowed(url):
        return None
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return None
    return url


def link(url: object, label_html: str) -> str:
    """An anchor to an https URL, or the bare label when the URL is not acceptable."""
    safe = safe_url(url)
    return f'<a href="{esc(safe)}">{label_html}</a>' if safe else label_html


def repo_facts(ctx: Context, project: Project) -> dict[str, Any]:
    repos = ctx.facts.get("repos")
    found = repos.get(project.get("repo")) if isinstance(repos, dict) else None
    return found if isinstance(found, dict) else {}


def repo_url(ctx: Context, project: Project) -> str:
    facts = repo_facts(ctx, project)
    handle = ctx.site["person"]["handle"]
    return facts.get("html_url") or f"https://github.com/{handle}/{project['repo']}"


def blob_url(ctx: Context, project: Project, path: str, anchor: str | None = None) -> str:
    facts = repo_facts(ctx, project)
    ref = facts.get("sha") or facts.get("default_branch") or "HEAD"
    url = f"{repo_url(ctx, project)}/blob/{quote(str(ref))}/{quote(path)}"
    return f"{url}#{quote(anchor, safe='')}" if anchor else url


def ordered(projects: dict[str, Project], tier: str) -> list[tuple[str, Project]]:
    """Projects of one tier as (slug, project), by order then slug."""
    chosen = [(s, p) for s, p in projects.items() if p.get("tier") == tier]
    return sorted(chosen, key=lambda item: (item[1].get("order", 0), item[0]))


def shown(projects: dict[str, Project]) -> list[tuple[str, Project]]:
    """Every project, featured first, then table, then footnote."""
    return [item for tier in ("featured", "table", "footnote") for item in ordered(projects, tier)]


def collected_date(ctx: Context) -> str:
    stamp = ctx.facts.get("collected_at")
    return stamp[:10] if isinstance(stamp, str) and stamp else "an unknown date"


def project_href(slug: str) -> str:
    return f"/projects/{quote(slug)}.html"


def claim_anchor(slug: str, claim_id: str) -> str:
    return "claim-" + re.sub(r"[^A-Za-z0-9_-]", "-", f"{slug}-{claim_id}")


def status_html(status: str) -> str:
    label, symbol, _ = STATUS_INFO.get(status, (status, "?", ""))
    return (
        f'<span class="status status-{esc(status)}">'
        f'<span aria-hidden="true">{symbol}</span> {esc(label)}</span>'
    )


def project_line(ctx: Context, project: Project) -> list[str]:
    """Origin, kind and test count shown under a project's name."""
    facts = repo_facts(ctx, project)
    tests = facts.get("tests") if isinstance(facts.get("tests"), dict) else {}
    items = [
        esc(ORIGIN_LABELS.get(project.get("origin"), "")),
        esc(KIND_LABELS.get(project.get("kind"), "")),
    ]
    if project.get("origin") == "fork" and is_count(tests.get("fork_added_functions")):
        items.append(f"{num(tests['fork_added_functions'])} tests added")
    elif is_count(tests.get("functions")):
        items.append(f"{num(tests['functions'])} test functions")
    return [item for item in items if item]


# ----- page frame ----------------------------------------------------------------------


def nav_html(path: str = "") -> str:
    """The primary nav; the link whose href equals the current page path is marked current."""
    items = "".join(
        f'<li><a href="{href}"{" aria-current=\"page\"" if href == path else ""}>{label}</a></li>'
        for label, href in NAV
    )
    return f"<ul>{items}</ul>"


def footer_html(ctx: Context) -> str:
    person = ctx.site["person"]
    repo, handle = person["site_repo"], person["handle"]
    base = f"https://github.com/{handle}/{repo}"
    items = [
        f"Facts collected {esc(collected_date(ctx))} from public default branches",
        '<a href="/method.html">Method</a>',
        '<a href="/method.html#verify">Verify this site</a>',
        '<a href="/facts.json">facts.json</a>',
        '<a href="/SHA256SUMS">SHA256SUMS</a>',
        link(f"{base}/attestations", "Attestations"),
        link(base, "Site source"),
    ]
    meta = "\n".join(f"<li>{item}</li>" for item in items)
    return (
        f'<p class="colophon"><strong>{esc(person["name"])}</strong>, {esc(person["role"])}</p>\n'
        f'<ul class="meta">\n{meta}\n</ul>'
    )


SHARE_PATH = f"/static/{assets.SHARE_IMAGE}"


def social_html(ctx: Context) -> str:
    """og:image tags and the Twitter card, or the text-only card when there is no PNG.

    The image URL is built from person.site_url; its size is the one read from the PNG
    header at build time. The alt text is copy.share_alt, else '<name>, <role>'.
    """
    person = ctx.site["person"]
    if ctx.share_size is None:
        return '<meta name="twitter:card" content="summary">\n'
    width, height = ctx.share_size
    default_alt = f"{person['name']}, {person['role']}"
    alt = esc(ctx.site["copy"].get("share_alt") or default_alt)
    image = esc(person["site_url"].rstrip("/") + SHARE_PATH)
    return (
        f'<meta property="og:image" content="{image}">\n'
        f'<meta property="og:image:width" content="{width}">\n'
        f'<meta property="og:image:height" content="{height}">\n'
        f'<meta property="og:image:alt" content="{alt}">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
        f'<meta name="twitter:image:alt" content="{alt}">\n'
    )


def verification_html(ctx: Context) -> str:
    """Search Console and Bing verification metas for the keys set in [verification]."""
    values = ctx.site.get("verification") or {}
    tags = (("google", "google-site-verification"), ("bing", "msvalidate.01"))
    return "".join(
        f'<meta name="{name}" content="{esc(values[key])}">\n'
        for key, name in tags
        if key in values
    )


def page(
    ctx: Context,
    title: str,
    description: str,
    path: str,
    body: str,
    *,
    indexable: bool = True,
    main_attrs: str = "",
    verification: str = "",
) -> str:
    """Wrap a body in the base template. title and description are already escaped.

    Every title except the home page's ends with " | " and the owner's name, added here once.

    An indexable page gets a canonical link and og:url, both the page's absolute URL. A page
    that is not indexable (the 404) gets a noindex robots meta and neither tag.

    verification is a block of meta tags placed after the share card and before the
    stylesheets; only the home page passes one.
    """
    person = ctx.site["person"]
    url = esc(person["site_url"].rstrip("/") + path)
    owner = esc(person["name"])
    if path != "/" and not title.endswith(owner):
        title = f"{title} | {owner}"
    if indexable:
        indexing = f'<link rel="canonical" href="{url}">\n'
        og_url = f'<meta property="og:url" content="{url}">\n'
    else:
        indexing = '<meta name="robots" content="noindex">\n'
        og_url = ""
    return ctx.template.substitute(
        title=title,
        description=description,
        indexing=indexing,
        og_url=og_url,
        og_type="website",
        social=social_html(ctx),
        verification=verification,
        icon_sizes=icons.FAVICON_SIZES,
        name=esc(person["name"]),
        brand_role=esc(person["role"]),
        nav=nav_html(path),
        main_attrs=main_attrs,
        body=body,
        footer=footer_html(ctx),
    )


def kicker_html(label: str) -> str:
    """A fixed short label above a heading. A paragraph, never a heading."""
    return f'<p class="kicker">{esc(label)}</p>\n' if label else ""


def section(ident: str, heading: str, inner: str, kicker: str = "") -> str:
    return (
        f'<section id="{ident}" aria-labelledby="{ident}-h">\n'
        f'{kicker_html(kicker)}<h2 id="{ident}-h">{heading}</h2>\n{inner}\n</section>'
    )


TOC_ENTRY = re.compile(
    r'<section id="([^"]+)" aria-labelledby="[^"]+">\n(?:<p class="kicker">[^<]*</p>\n)?'
    r'<h2 id="[^"]+">(.*?)</h2>'
)


def toc_html(parts: list[str]) -> str:
    """A contents strip linking each rendered section that has an id; empty when none."""
    items = []
    for part in parts:
        for ident, heading in TOC_ENTRY.findall(part):
            text = re.sub(r"<[^>]+>", "", heading)
            items.append(f'<li><a href="#{ident}">{text}</a></li>')
    if not items:
        return ""
    return f'<nav class="toc" aria-label="On this page">\n<ul>{"".join(items)}</ul>\n</nav>'


# ----- index ---------------------------------------------------------------------------


DECADE_WORDS = {
    10: "ten",
    20: "twenty",
    30: "thirty",
    40: "forty",
    50: "fifty",
    60: "sixty",
    70: "seventy",
    80: "eighty",
    90: "ninety",
}
MARK_LINK = '<span class="mark"><a href="/#self-reported">(self-reported)</a></span>'


def _collected_year(facts: dict[str, Any]) -> int | None:
    stamp = facts.get("collected_at")
    match = re.match(r"(\d{4})-", stamp) if isinstance(stamp, str) else None
    return int(match.group(1)) if match else None


def career_line(site: dict[str, Any], facts: dict[str, Any]) -> str:
    entries = [e for e in site.get("career", []) if is_count(e.get("from"))]
    if not entries:
        return ""
    first = min(entries, key=lambda e: e["from"])
    person = site.get("person")
    field_name = esc((person.get("field") if isinstance(person, dict) else None) or "technology")
    start = esc(first["from"])
    place = f"{esc(first['org'])} {esc(first['role'])}"
    year = _collected_year(facts)
    words = DECADE_WORDS.get((year - first["from"]) // 10 * 10) if year is not None else None
    if words:
        sentence = f"More than {words} years in {field_name}, beginning in {place} in {start}."
    else:
        sentence = f"Working in {field_name} since {start}, beginning in {place}."
    return f"{sentence} {MARK_LINK}"


def fact_lines(ctx: Context) -> list[str]:
    aggregates = (
        ctx.facts.get("aggregates") if isinstance(ctx.facts.get("aggregates"), dict) else {}
    )
    lines = [career_line(ctx.site, ctx.facts)]
    supply = ("actions_sha_pinned", "shown_repos", "attestation")
    if all(is_count(aggregates.get(key)) for key in supply):
        lines.append(
            f"{num(aggregates['actions_sha_pinned'])} of {num(aggregates['shown_repos'])} shown "
            "repositories pin every GitHub Action they use to a commit SHA, and "
            f"{num(aggregates['attestation'])} have a workflow step that attests or verifies "
            "build provenance."
        )
    if is_count(aggregates.get("featured_test_functions")):
        lines.append(
            f"{num(aggregates['featured_test_functions'])} test functions in the featured work."
        )
    return [line for line in lines if line]


def contact_links(ctx: Context, same_as: bool = True) -> list[str]:
    """Contact anchors; sameAs is only valid inside the Person scope, so the contact
    section (outside it) passes same_as=False and keeps rel="me" only."""
    prop = ' itemprop="sameAs"' if same_as else ""
    contact = ctx.site["contact"]
    linkedin, email = contact["linkedin"], contact["email"]
    if linkedin.startswith("https://www.linkedin.com/"):
        first = f'<a class="button" href="{esc(linkedin)}" rel="me"{prop}>LinkedIn</a>'
    else:
        first = f"LinkedIn: {esc(linkedin)}"
    second = f'<a href="mailto:{esc(email)}">{esc(email)}</a>' if "@" in email else esc(email)
    items = [first, second]
    github = safe_url(contact.get("github"))
    if github:
        items.append(f'<a href="{esc(github)}" rel="me"{prop}>GitHub</a>')
    return items


DIAGRAM_HEADING = "Each featured project is drawn where it crosses a trust boundary"


def diagram_html(ctx: Context, scope: str, top: int = 3) -> str:
    """The trust-boundary panel diagram and its text table for 'featured' or 'all' projects.

    `top` is the panel's first heading level: 3 under an h2 (the home page diagram heading and
    the security page's).
    """
    mdl = diagram.model(ctx.projects, ctx.facts, scope)
    return diagram.diagram_html(mdl, ctx.projects, scope, top)


def hero_html(ctx: Context) -> str:
    person = ctx.site["person"]
    pitch = ctx.prose(ctx.site["copy"]["pitch"], "content/site.toml")
    facts = "".join(f"<li>{line}</li>" for line in fact_lines(ctx))
    heading = ctx.site_heading("diagram", DIAGRAM_HEADING)
    figure = (
        f'<div class="hero-diagram"><h2>{heading}</h2>\n'
        f'{diagram_html(ctx, "featured", top=3)}</div>'
    )
    focus_terms = person.get("focus", [])
    terms = "".join(f"<span>{esc(term)}</span>" for term in focus_terms)
    focus = f'<p class="focus">{terms}</p>\n' if terms else ""
    site_url = esc(person["site_url"].rstrip("/") + "/")
    identity = (
        f'<meta itemprop="alternateName" content="{esc(person["handle"])}">\n'
        f'<link itemprop="url" href="{site_url}">\n'
        + "".join(f'<meta itemprop="knowsAbout" content="{esc(t)}">\n' for t in focus_terms)
    )
    return (
        '<section class="hero" aria-labelledby="top" itemprop="mainEntity" itemscope '
        'itemtype="https://schema.org/Person">\n<div class="hero-text">\n'
        f'<h1 id="top" itemprop="name">{esc(person["name"])}</h1>\n'
        f'<p class="role" itemprop="jobTitle">{esc(person["role"])}</p>\n{focus}'
        f'<p class="pitch" itemprop="description">{pitch}</p>\n{identity}'
        f'<ul class="facts">{facts}</ul>\n'
        f'<p class="actions">{" ".join(contact_links(ctx))}</p>\n</div>\n{figure}\n</section>'
    )


def featured_row(ctx: Context, slug: str, project: Project) -> str:
    file = content.project_file(slug)
    meta = "".join(f"<li>{item}</li>" for item in project_line(ctx, project))
    reach = diagram.reach_line(project)
    reaches = f'\n<p class="reaches">{esc(reach)}</p>' if reach else ""
    return (
        f'<article class="row">\n<h3><a href="{project_href(slug)}">'
        f"{esc(project['title'])}</a></h3>\n"
        f'<p class="why">{ctx.prose(project["why"], file)}</p>\n'
        f'<p class="summary">{ctx.prose(project["summary"], file)}</p>{reaches}\n'
        f'<ul class="meta">{meta}</ul>\n</article>'
    )


def work_html(ctx: Context) -> str:
    rows = "\n".join(featured_row(ctx, s, p) for s, p in ordered(ctx.projects, "featured"))
    heading = ctx.site_heading("work", "Selected work")
    link_all = '<p><a href="/projects/">All shown projects, grouped by kind</a></p>'
    body = (rows or "<p>No featured projects yet.</p>") + "\n" + link_all
    return section("work", heading, body, "Selected work")


WRITING_PROJECTS = ("hacs-red-team", "solarwinds")
WRITING_SECURITY_LINK = ("/security.html#threat-models", "Threat models on the security page")


def writing_html(ctx: Context) -> str:
    """A short list of linked analysis pages; '' without the optional headings.writing key."""
    heading = ctx.site_heading("writing", "")
    if not heading:
        return ""
    present = dict(ordered(ctx.projects, "featured"))  # only featured projects have pages
    items = [
        f'<li><a href="{project_href(slug)}">{esc(present[slug]["title"])}</a></li>'
        for slug in WRITING_PROJECTS
        if slug in present
    ]
    href, label = WRITING_SECURITY_LINK
    items.append(f'<li><a href="{href}">{esc(label)}</a></li>')
    body = "\n".join(items)
    return section("writing", heading, f"<ul>\n{body}\n</ul>", "Writing")


def ranked_claims(ctx: Context) -> list[tuple[str, Project, dict[str, Any]]]:
    found = [
        (slug, project, claim)
        for slug, project in shown(ctx.projects)
        for claim in project.get("claim", [])
        if claim.get("status") == "enforced" and claim.get("rank")
    ]
    order = {slug: index for index, (slug, _) in enumerate(shown(ctx.projects))}
    found.sort(key=lambda c: (c[2]["rank"], order[c[0]], c[2]["id"]))
    return found[:TOP_CLAIMS]


def top_claims_html(ctx: Context) -> str:
    items = []
    areas = dict(CONTROL_FAMILIES)
    for slug, project, claim in ranked_claims(ctx):
        text = ctx.prose(claim["text"], content.project_file(slug))
        href = f"/security.html#{claim_anchor(slug, claim['id'])}"
        items.append(
            f"<li>{status_html(claim['status'])} {text} "
            f'<a href="{esc(href)}">Evidence for {esc(project["title"])}: '
            f'{esc(areas[claim["control"]])}</a></li>'
        )
    if not items:
        return ""
    intro = ctx.site["copy"].get("claims_intro")
    lead = f"<p>{ctx.prose(intro, 'content/site.toml')}</p>" if intro else ""
    inner = f'{lead}<ul class="claims">{"".join(items)}</ul>'
    return section(
        "claims", ctx.site_heading("claims", "Security claims that a test backs"), inner,
        "Security claims",
    )


def how_html(ctx: Context) -> str:
    if ctx.site["ai"]["disclosure"] == "off":
        return ""
    text = ctx.prose(ctx.site["copy"]["how_i_build"], "content/site.toml")
    more = ""
    if ctx.site["ai"]["disclosure"] == "process":
        more = ' <a href="/method.html#authorship">Authorship totals</a>'
    return section("how", ctx.site_heading("how", "How I build"), f"<p>{text}{more}</p>", "Process")


def table_row(ctx: Context, slug: str, project: Project) -> str:
    name = link(repo_url(ctx, project), esc(project["title"]))
    summary = ctx.prose(project["summary"], content.project_file(slug))
    line = ", ".join(project_line(ctx, project))
    return (
        f'<tr><th scope="row" data-label="Project">{name}</th>'
        f'<td data-label="What it does">{summary}</td>'
        f'<td data-label="Details">{line}</td></tr>'
    )


def group_table(ctx: Context, title: str, rows: list[tuple[str, Project]]) -> str:
    body = "\n".join(table_row(ctx, s, p) for s, p in rows)
    return (
        f'<table class="stack index-table">\n<caption>{esc(title)}</caption>\n'
        '<thead><tr><th scope="col">'
        'Project</th><th scope="col">What it does</th><th scope="col">Details</th></tr></thead>\n'
        f"<tbody>\n{body}\n</tbody>\n</table>"
    )


def table_groups(ctx: Context) -> list[tuple[str, list[tuple[str, Project]]]]:
    """(group title, rows) for every group that has a table-tier project, in GROUP_TITLES order."""
    return _table_groups(ctx.projects)


def _table_groups(projects: dict[str, Project]) -> list[tuple[str, list[tuple[str, Project]]]]:
    found = []
    for group, title in GROUP_TITLES:
        rows = [(s, p) for s, p in ordered(projects, "table") if p.get("group") == group]
        if rows:
            found.append((title, rows))
    return found


def everything_html(ctx: Context) -> str:
    tables = [group_table(ctx, title, rows) for title, rows in table_groups(ctx)]
    notes = "".join(
        f"<li>{link(repo_url(ctx, p), esc(p['title']))}: "
        f"{ctx.prose(p['summary'], content.project_file(s))}</li>"
        for s, p in ordered(ctx.projects, "footnote")
    )
    if notes:
        tables.append(f"<h3>Also published</h3>\n<ul>{notes}</ul>")
    return section(
        "everything",
        ctx.site_heading("everything", "Everything else I publish"),
        "\n".join(tables) or "<p>None.</p>",
    )


def join_words(items: list[str]) -> str:
    """Join items as a readable English list: 'a', 'a and b', 'a, b and c'."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


EXPERTISE_ROWS = (("domains", "Domains"), ("frameworks", "Frameworks"), ("sectors", "Sectors"))


def expertise_html(site: dict[str, Any]) -> str:
    """The optional [expertise] table as a spec list; empty when nothing is set."""
    table = site.get("expertise") or {}
    rows = []
    for key, label in EXPERTISE_ROWS:
        items = [esc(item) for item in table.get(key) or []]
        if items:
            rows.append(f"<dt>{label}</dt><dd>{'; '.join(items)}</dd>")
    talks = [esc(item) for item in table.get("talks") or []]
    if talks:
        sentence = f"I have given talks and presentations on {join_words(talks)}."
        rows.append(f"<dt>Talks</dt><dd>{sentence} {MARK_LINK}</dd>")
    if not rows:
        return ""
    return f'<dl class="expertise spec">{"".join(rows)}</dl>'


def career_html(site: dict[str, Any]) -> str:
    items = []
    for entry in site.get("career", []):
        end = esc(entry["to"]) if "to" in entry else "present"
        note = f"{esc(entry['note'])} " if entry.get("note") else ""
        items.append(
            f'<li><p class="years num">{esc(entry["from"])} to {end}</p>'
            f'<div><p class="post"><strong>{esc(entry["role"])}</strong>, {esc(entry["org"])}</p>'
            f'<p>{note}<span class="mark">(self-reported)</span></p></div></li>'
        )
    if not items:
        return ""
    explainer = (
        '<p class="note" id="self-reported">Career entries and talks are self-reported: '
        "they come from me, not from the repositories, so nothing on this site checks them.</p>"
    )
    return f'<ol class="record">{"".join(items)}</ol>\n{explainer}'


def about_html(ctx: Context) -> str:
    paragraphs = "\n".join(
        f"<p>{ctx.prose(text, 'content/site.toml')}</p>" for text in ctx.site["copy"]["about"]
    )
    heading = ctx.site_heading("about", "About")
    parts = [expertise_html(ctx.site), paragraphs, career_html(ctx.site)]
    return section("about", heading, "\n".join(p for p in parts if p), "Experience")


def contact_html(ctx: Context) -> str:
    links = " ".join(contact_links(ctx, same_as=False))
    inner = f'<p class="actions">{links}</p>\n{PRINT_NOTE}'
    return section("contact", ctx.site_heading("contact", "Contact"), inner, "Contact")


def index_page(ctx: Context) -> str:
    person = ctx.site["person"]
    parts = [
        hero_html(ctx), about_html(ctx), work_html(ctx), writing_html(ctx), top_claims_html(ctx),
        how_html(ctx), contact_html(ctx),
    ]  # fmt: skip
    copy = ctx.site["copy"]
    description = copy.get("home_description") or (
        f"{person['name']}, {person['role']}: Home Assistant integrations, apps and cards, "
        "with the evidence behind every security claim."
    )
    title = copy.get("home_title") or f"{person['name']}, {person['role']}"
    return page(
        ctx, esc(title), esc(description), "/", "\n".join(p for p in parts if p),
        main_attrs=' itemscope itemtype="https://schema.org/ProfilePage"',
        verification=verification_html(ctx),
    )  # fmt: skip


def featured_list_html(ctx: Context, heading_id: str, heading: str) -> str:
    """A linked list of the featured projects in a section, or '' when there are none."""
    items = "\n".join(
        f'<li><a href="{project_href(slug)}">{esc(project["title"])}</a></li>'
        for slug, project in ordered(ctx.projects, "featured")
    )
    if not items:
        return ""
    return (
        f'<section aria-labelledby="{heading_id}">\n<h2 id="{heading_id}">{esc(heading)}</h2>\n'
        f"<ul>\n{items}\n</ul>\n</section>\n"
    )


def projects_index_description(name: str, projects: dict[str, Project]) -> str:
    """The meta description of /projects/, unescaped; DESCRIPTION-LENGTH measures it."""
    kinds = ", ".join(title.lower() for title, _rows in _table_groups(projects))
    if kinds:
        return f"Every project shown on {name}'s site, grouped by kind: {kinds}."
    return f"Every project shown on {name}'s site."


def projects_index_page(ctx: Context) -> str:
    """The full project table, served as /projects/ (dist/projects/index.html)."""
    description = projects_index_description(ctx.site["person"]["name"], ctx.projects)
    intro = '<section aria-labelledby="top">\n<h1 id="top">All shown projects</h1>\n</section>'
    featured = featured_list_html(
        ctx,
        "featured-h",
        "The featured projects are drawn on the home page and have their own pages",
    )
    body = f"{intro}\n{featured}{everything_html(ctx)}"
    return page(ctx, "All shown projects", esc(description), "/projects/", body)


def not_found_page(ctx: Context) -> str:
    body = (
        '<section aria-labelledby="top">\n<h1 id="top">Page not found</h1>\n'
        '<p>That page does not exist. Start from the <a href="/">home page</a>, the '
        '<a href="/security.html">security page</a> or the <a href="/method.html">method</a>.'
        "</p>\n</section>"
    )
    featured = featured_list_html(ctx, "featured-h", "Featured projects")
    if featured:
        body += "\n" + featured.rstrip("\n")
    return page(
        ctx, "Page not found", "This page does not exist.", "/404.html", body, indexable=False
    )

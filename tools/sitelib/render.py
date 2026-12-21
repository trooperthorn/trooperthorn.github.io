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
    ("Risk", "/#approach"),
    ("Work", "/#work"),
    ("Evidence", "/security.html"),
    ("Contact", "/#contact"),
)
PRINT_NOTE = (
    '<p class="note print-hide">Need a resume? Print this page or save it as a PDF.</p>'
)
TOP_CLAIMS = 5
LEAD_PROJECTS = 3  # featured projects shown in full on the home page; the rest are listed
RISK_LABELS = {
    "avoid": "Avoided", "reduce": "Reduced", "transfer": "Transferred", "accept": "Accepted",
}  # fmt: skip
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


def nav_parent(path: str) -> str:
    """The nav target a page belongs under when it is not in the nav itself."""
    if path.startswith("/projects/"):
        return "/#work"
    return "/security.html" if path == "/method.html" else ""


def nav_html(path: str = "", *, risk: bool = True) -> str:
    """The primary nav. The current page is marked "page"; the section a page sits under, "true".

    Without risk rows the home page has no #approach section, so `risk=False` drops its link.
    """
    parent = nav_parent(path)
    items = []
    for label, href in NAV:
        if href == "/#approach" and not risk:
            continue
        current = ' aria-current="page"' if href == path else ""
        if parent and href == parent:
            current = ' aria-current="true"'
        items.append(f'<li><a href="{href}"{current}>{label}</a></li>')
    return f"<ul>{''.join(items)}</ul>"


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
        nav=nav_html(path, risk=bool(ctx.site.get("risk"))),
        main_attrs=main_attrs,
        body=body,
        footer=footer_html(ctx),
    )


def kicker_html(label: str) -> str:
    """A fixed short label above a heading. A paragraph, never a heading."""
    return f'<p class="kicker">{esc(label)}</p>\n' if label else ""


def section(ident: str, heading: str, inner: str, kicker: str = "", wide: bool = False) -> str:
    """A section with its heading beside its body on wide screens, or above it when wide."""
    css = ' class="wide"' if wide else ""
    return (
        f'<section id="{ident}" aria-labelledby="{ident}-h"{css}>\n<div class="section-head">\n'
        f'{kicker_html(kicker)}<h2 id="{ident}-h">{heading}</h2>\n</div>\n'
        f'<div class="section-body">\n{inner}\n</div>\n</section>'
    )


TOC_ENTRY = re.compile(
    r'<section id="([^"]+)" aria-labelledby="[^"]+"(?: class="wide")?>\n'
    r'<div class="section-head">\n(?:<p class="kicker">([^<]*)</p>\n)?'
    r'<h2 id="[^"]+">(.*?)</h2>'
)


def toc_html(parts: list[str]) -> str:
    """A contents strip linking each rendered section that has an id; empty when none.

    The label is the section's short kicker, or its heading when it has no kicker.
    """
    items = []
    for part in parts:
        for ident, kicker, heading in TOC_ENTRY.findall(part):
            text = kicker or re.sub(r"<[^>]+>", "", heading)
            items.append(f'<li><a href="#{ident}">{text}</a></li>')
    if not items:
        return ""
    return (
        '<nav class="toc" aria-label="On this page">\n<p class="kicker">On this page</p>\n'
        f'<ul>{"".join(items)}</ul>\n</nav>'
    )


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


def supply_line(ctx: Context) -> str:
    """The supply-chain count sentence, or '' unless every aggregate it needs is a number."""
    aggregates = ctx.facts.get("aggregates")
    aggregates = aggregates if isinstance(aggregates, dict) else {}
    supply = ("actions_sha_pinned", "shown_repos", "attestation")
    if not all(is_count(aggregates.get(key)) for key in supply):
        return ""
    return (
        f"{num(aggregates['actions_sha_pinned'])} of {num(aggregates['shown_repos'])} shown "
        "repositories pin every GitHub Action they use to a commit SHA, and "
        f"{num(aggregates['attestation'])} have a workflow step that attests or verifies "
        "build provenance."
    )


def family_claims(ctx: Context, family: str) -> list[tuple[str, Project, dict[str, Any]]]:
    """(slug, project, claim) for every claim of one control family, in shown order."""
    return [
        (slug, project, claim)
        for slug, project in shown(ctx.projects)
        for claim in project.get("claim", [])
        if claim.get("control") == family
    ]


def status_counts(claims: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """(status, count) for each status in use, in STATUS_INFO order."""
    found = [claim.get("status") for claim in claims]
    return [(status, found.count(status)) for status in STATUS_INFO if status in found]


def register_map_html(ctx: Context) -> str:
    """One row per control area with a mark per claim, then a key that counts each status.

    Every number is counted from the loaded claims, so the map cannot drift from the register.
    """
    rows, everything = [], []
    for family, title in CONTROL_FAMILIES:
        claims = [claim for _, _, claim in family_claims(ctx, family)]
        if not claims:
            continue
        everything += claims
        counts = status_counts(claims)
        ticks = "".join(f'<i class="tick status-{esc(s)}"></i>' * n for s, n in counts)
        spoken = join_words([f"{n} {STATUS_INFO[s][0].lower()}" for s, n in counts])
        rows.append(
            f'<li><a href="/security.html#register-{family}">{esc(title)}</a> '
            f'<span class="map-count">{num(dict(counts).get("enforced", 0))} of '
            f"{num(len(claims))} enforced</span>"
            f'<span class="ticks" aria-hidden="true">{ticks}</span>'
            f'<span class="visually-hidden">: {spoken}</span></li>'
        )
    if not rows:
        return ""
    key = "".join(
        f'<li><i class="tick status-{esc(s)}" aria-hidden="true"></i>{num(n)} '
        f"{esc(STATUS_INFO[s][0].lower())}</li>"
        for s, n in status_counts(everything)
    )
    return f'<ul class="register-map">{"".join(rows)}</ul>\n<ul class="map-key">{key}</ul>'


def linkedin_link(ctx: Context, prop: str = "") -> str:
    url = ctx.site["contact"]["linkedin"]
    if not url.startswith("https://www.linkedin.com/"):
        return f"LinkedIn: {esc(url)}"
    return f'<a class="button" href="{esc(url)}" rel="me"{prop}>LinkedIn</a>'


def email_link(ctx: Context) -> str:
    email = ctx.site["contact"]["email"]
    if "@" not in email:
        return esc(email)
    return f'<a class="button primary" href="mailto:{esc(email)}">{esc(email)}</a>'


def contact_links(ctx: Context) -> list[str]:
    """Email, LinkedIn and GitHub for the contact section, which is outside the Person scope."""
    items = [email_link(ctx), linkedin_link(ctx)]
    github = safe_url(ctx.site["contact"].get("github"))
    if github:
        items.append(f'<a href="{esc(github)}" rel="me">GitHub</a>')
    return items


def diagram_html(ctx: Context, scope: str, top: int = 3) -> str:
    """The trust-boundary panel diagram and its text table for 'featured' or 'all' projects.

    `top` is the panel's first heading level: 3 under the security page's h2.
    """
    mdl = diagram.model(ctx.projects, ctx.facts, scope)
    return diagram.diagram_html(mdl, ctx.projects, scope, top)


def identity_html(ctx: Context) -> str:
    """Person microdata that has no visible text of its own on the cover."""
    person = ctx.site["person"]
    site_url = esc(person["site_url"].rstrip("/") + "/")
    github = safe_url(ctx.site["contact"].get("github"))
    same = f'<link itemprop="sameAs" href="{esc(github)}">\n' if github else ""
    return (
        f'<meta itemprop="alternateName" content="{esc(person["handle"])}">\n'
        f'<link itemprop="url" href="{site_url}">\n{same}'
        + "".join(
            f'<meta itemprop="knowsAbout" content="{esc(term)}">\n'
            for term in person.get("focus", [])
        )
    )


def cover_checked_html(ctx: Context) -> str:
    """The checkable side of the cover: the register map."""
    register = register_map_html(ctx)
    if not register:
        return ""
    return (
        '<p class="cover-line"><span>Trust boundary</span></p>\n<div class="cover-shown">\n'
        f"{kicker_html('What you can check')}"
        "<h2>Every security claim, by control area and status</h2>\n"
        '<p class="note">These are claims about my public home automation projects, not about '
        "an employer's systems.</p>\n"
        f"{register}\n"
        '<p class="note"><a href="/security.html#statuses">What each status does and does not '
        "guarantee</a></p>\n</div>\n"
    )


def hero_html(ctx: Context) -> str:
    """The cover: what Sean says on one side of the trust boundary, what a reader can check
    on the other."""
    person, copy = ctx.site["person"], ctx.site["copy"]
    statement = copy.get("statement")
    lead = f'<p class="statement">{esc(statement)}</p>\n' if statement else ""
    career = career_line(ctx.site, ctx.facts)
    career = f'<p class="career-line">{career}</p>\n' if career else ""
    if copy.get("leadership"):
        career = f'<p class="career-line">{esc(copy["leadership"])} {MARK_LINK}</p>\n{career}'
    actions = " ".join(
        (
            email_link(ctx),
            linkedin_link(ctx, ' itemprop="sameAs"'),
            '<a href="/security.html">Review the evidence</a>',
        )
    )
    return (
        '<section class="hero" aria-labelledby="top" itemprop="mainEntity" itemscope '
        'itemtype="https://schema.org/Person">\n<div class="cover-said">\n'
        f"{kicker_html('What I tell you')}"
        f'<h1 id="top" itemprop="name">{esc(person["name"])}</h1>\n'
        f'<p class="role" itemprop="jobTitle">{esc(person["role"])}</p>\n{lead}'
        f'<p class="pitch" itemprop="description">{ctx.prose(copy["pitch"], "content/site.toml")}'
        f"</p>\n{identity_html(ctx)}{career}"
        f'<p class="actions">{actions}</p>\n{PRINT_NOTE}\n</div>\n'
        f"{cover_checked_html(ctx)}</section>"
    )


def featured_row(ctx: Context, slug: str, project: Project) -> str:
    file = content.project_file(slug)
    meta = "".join(f"<li>{item}</li>" for item in project_line(ctx, project))
    return (
        f'<article class="row">\n{kicker_html(project.get("discipline", ""))}'
        f'<h3><a href="{project_href(slug)}">{esc(project["title"])}</a></h3>\n'
        f'<p class="why">{ctx.prose(project["why"], file)}</p>\n'
        f'<p class="summary">{ctx.prose(project["summary"], file)}</p>\n'
        f'<ul class="meta">{meta}</ul>\n</article>'
    )


def private_projects(ctx: Context) -> list[dict[str, Any]]:
    """The private repositories Sean describes; they have no facts, claims or links."""
    return ctx.site.get("private", [])


def also_item(slug: str, title: str, note_html: str) -> str:
    note = f' <span class="also-note">{note_html}</span>' if note_html else ""
    return f'<li><a href="{project_href(slug)}">{esc(title)}</a>{note}</li>'


def also_html(ctx: Context, rows: list[tuple[str, Project]]) -> str:
    """The featured projects not shown in full, then the private ones, as one compact list."""
    items = [also_item(s, p["title"], esc(p.get("discipline", ""))) for s, p in rows]
    items += [
        also_item(entry["slug"], entry["title"], "Private repository, described only")
        for entry in private_projects(ctx)
    ]
    if not items:
        return ""
    return f'<h3 class="also-h">Also featured</h3>\n<ul class="also">{"".join(items)}</ul>'


def work_html(ctx: Context) -> str:
    featured = ordered(ctx.projects, "featured")
    rows = "\n".join(featured_row(ctx, s, p) for s, p in featured[:LEAD_PROJECTS])
    intro = ctx.site["copy"].get("work_intro")
    lead = f'<p class="lead">{ctx.prose(intro, "content/site.toml")}</p>' if intro else ""
    links = (
        '<p class="onward"><a href="/projects/">All shown projects, grouped by kind</a> '
        '<a href="/security.html#diagram">Every connection and the trust boundary it crosses</a>'
        "</p>"
    )
    parts = [
        lead, rows or "<p>No featured projects yet.</p>",
        also_html(ctx, featured[LEAD_PROJECTS:]), links,
    ]  # fmt: skip
    heading = ctx.site_heading("work", "Selected work")
    return section("work", heading, "\n".join(p for p in parts if p), "Selected work")


def risk_evidence(ctx: Context, entry: dict[str, Any]) -> str:
    """The claim a risk row rests on, with its status, or the project's known limits."""
    slug = entry["project"]
    project = ctx.projects.get(slug, {})
    title = esc(project.get("title", slug))
    for claim in project.get("claim", []):
        if claim["id"] == entry.get("claim"):
            href = f"/security.html#{claim_anchor(slug, claim['id'])}"
            return (
                f"{status_html(claim['status'])} "
                f'<a href="{esc(href)}">{title}: <code>{esc(claim["id"])}</code></a>'
            )
    return f'<a href="{project_href(slug)}#limits">{title}: known limits</a>'


def risk_html(ctx: Context) -> str:
    """The risk decisions: each risk, what was decided and done, and what remains."""
    file = "content/site.toml"
    rows = "\n".join(
        f'<tr><th scope="row" data-label="Risk">{ctx.prose(e["risk"], file)}</th>'
        f'<td data-label="Decision"><strong class="decision">{RISK_LABELS[e["decision"]]}</strong> '
        f"{ctx.prose(e['treatment'], file)}</td>"
        f'<td data-label="Residual risk">{ctx.prose(e["remains"], file)}</td>'
        f'<td data-label="Evidence">{risk_evidence(ctx, e)}</td></tr>'
        for e in ctx.site.get("risk", [])
    )
    if not rows:
        return ""
    intro = ctx.site["copy"].get("risk_intro")
    lead = f'<p class="lead">{ctx.prose(intro, file)}</p>\n' if intro else ""
    table = (
        '<table class="stack risk-table">\n<thead><tr><th scope="col">Risk</th>'
        '<th scope="col">Decision</th><th scope="col">Residual risk</th>'
        f'<th scope="col">Evidence</th></tr></thead>\n<tbody>\n{rows}\n</tbody>\n</table>'
    )
    heading = ctx.site_heading("approach", "Risk decisions")
    return section("approach", heading, lead + table, "Risk decisions", wide=True)


def writing_html(ctx: Context) -> str:
    """The governance documents content marks record = true; '' without headings.writing."""
    heading = ctx.site_heading("writing", "")
    items = "\n".join(
        f'<li><span class="project-name">{esc(project["title"])}</span> '
        f"{link(blob_url(ctx, project, doc['path']), esc(doc['label']))}</li>"
        for _, project in shown(ctx.projects)
        for doc in project.get("docs", [])
        if doc.get("record") is True
    )
    if not heading or not items:
        return ""
    more = '<p><a href="/security.html#threat-models">All published threat models</a></p>'
    body = f'<ul class="threats">\n{items}\n</ul>\n{more}'
    return section("writing", heading, body, "Governance records")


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
        text = ctx.prose(claim.get("brief") or claim["text"], content.project_file(slug))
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
    more = '<p><a href="/security.html#register">Every claim, including the weaker ones</a></p>'
    inner = f'{lead}<ul class="claims">{"".join(items)}</ul>\n{more}'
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
    heading = ctx.site_heading("how", "How I build")
    return section("how", heading, f"<p>{text}{more}</p>", "Governance")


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
        "All projects",
        wide=True,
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
        rows.append(f"<dt>Talks</dt><dd>{sentence}</dd>")
    if not rows:
        return ""
    return f'<dl class="expertise spec">{"".join(rows)}</dl>'


def leadership_html(site: dict[str, Any]) -> str:
    """The optional [[leadership]] rows as a spec list."""
    rows = "".join(
        f"<dt>{esc(entry['area'])}</dt><dd>{esc(entry['text'])}</dd>"
        for entry in site.get("leadership", [])
    )
    return f'<dl class="leadership spec">{rows}</dl>' if rows else ""


def career_html(site: dict[str, Any]) -> str:
    items = []
    for entry in site.get("career", []):
        end = esc(entry["to"]) if "to" in entry else "present"
        note = f"<p>{esc(entry['note'])}</p>" if entry.get("note") else ""
        items.append(
            f'<li><p class="years num">{esc(entry["from"])} to {end}</p>'
            f'<div><p class="post"><strong>{esc(entry["role"])}</strong>, {esc(entry["org"])}</p>'
            f"{note}</div></li>"
        )
    return f'<ol class="record">{"".join(items)}</ol>' if items else ""


SELF_REPORTED = (
    '<p class="note" id="self-reported">Everything in this section is self-reported: it comes '
    "from me, not from the repositories, so nothing on this site checks it.</p>"
)


def about_html(ctx: Context) -> str:
    paragraphs = "\n".join(
        f"<p>{ctx.prose(text, 'content/site.toml')}</p>" for text in ctx.site["copy"]["about"]
    )
    heading = ctx.site_heading("about", "About")
    parts = [
        SELF_REPORTED, leadership_html(ctx.site), career_html(ctx.site),
        expertise_html(ctx.site), paragraphs,
    ]  # fmt: skip
    return section("about", heading, "\n".join(p for p in parts if p), "Experience")


def contact_html(ctx: Context) -> str:
    inner = f'<p class="actions">{" ".join(contact_links(ctx))}</p>'
    return section("contact", ctx.site_heading("contact", "Contact"), inner, "Contact")


def index_page(ctx: Context) -> str:
    person = ctx.site["person"]
    parts = [
        hero_html(ctx), about_html(ctx), risk_html(ctx), work_html(ctx), top_claims_html(ctx),
        writing_html(ctx), how_html(ctx), contact_html(ctx),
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


def featured_list_html(ctx: Context, heading: str) -> str:
    """The featured projects with the discipline each one shows, or '' when there are none."""
    items = "".join(
        also_item(slug, project["title"], esc(project.get("discipline", "")))
        for slug, project in ordered(ctx.projects, "featured")
    )
    if not items:
        return ""
    return section("featured", esc(heading), f'<ul class="also">{items}</ul>', "Featured") + "\n"


def private_list_html(ctx: Context) -> str:
    """The private projects Sean describes, each linked to its description; '' when none."""
    items = "".join(
        also_item(e["slug"], e["title"], ctx.prose(e["summary"], "content/site.toml"))
        for e in private_projects(ctx)
    )
    if not items:
        return ""
    heading = ctx.site_heading("private", "Private projects")
    return section("private", heading, f'<ul class="also">{items}</ul>', "Private") + "\n"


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
    featured = featured_list_html(ctx, "These projects have their own evidence pages")
    body = f"{intro}\n{featured}{private_list_html(ctx)}{everything_html(ctx)}"
    return page(ctx, "All shown projects", esc(description), "/projects/", body)


def not_found_page(ctx: Context) -> str:
    body = (
        '<section aria-labelledby="top">\n<h1 id="top">Page not found</h1>\n'
        '<p>That page does not exist. Start from the <a href="/">home page</a>, the '
        '<a href="/security.html">security page</a> or the <a href="/method.html">method</a>.'
        "</p>\n</section>"
    )
    featured = featured_list_html(ctx, "Featured projects")
    if featured:
        body += "\n" + featured.rstrip("\n")
    return page(
        ctx, "Page not found", "This page does not exist.", "/404.html", body, indexable=False
    )

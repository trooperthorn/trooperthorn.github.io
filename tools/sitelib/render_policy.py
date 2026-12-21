"""The security page and the method page."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sitelib import htmlrules, markup
from sitelib.render import (
    CONTROL_FAMILIES,
    MATRIX_COLUMNS,
    STATUS_INFO,
    THREAT_MODEL,
    Context,
    Project,
    blob_url,
    diagram_html,
    esc,
    family_claims,
    is_count,
    link,
    num,
    page,
    register_map_html,
    repo_facts,
    repo_url,
    section,
    shown,
    supply_line,
    toc_html,
)
from sitelib.render_project import as_dict, claim_item

# One plain sentence per exclusion reason; keys must equal content.EXCLUDE_REASONS.
# Each sentence is true of every repository that carries the reason in excluded.toml.
REASON_TEXT = {
    "scaffold": "Is a placeholder with no working code of its own, so it is not shown here.",
    "not-ready": "Is unfinished or is a test copy of a shown project, so it is not shown here.",
    "untested": "Is not yet covered by enough testing to show it works, so it is not shown here.",
    "unverified": (
        "Has not been checked on the hardware or running installation it is meant for, "
        "so it is not shown here."
    ),
    "sanitize": "Still needs a cleanup of files it should not publish, so it is not shown here.",
    "auth-bypass": (
        "Publishes its web UI on a direct host port that does not go through Home Assistant "
        "sign-in, so it is not shown here."
    ),
    "trivial-fork": (
        "Is a fork whose own changes are small or have no tests, so it is not shown here."
    ),
    "library-fork": (
        "Is a fork of a software library rather than a project of its own, so it is not shown here."
    ),
    "reference-clone": (
        "Is a copy of another project's source with upstream history only, so it is not shown here."
    ),
    "non-ha": (
        "Is a standalone tool or service rather than a Home Assistant integration, app or "
        "card, so it is not shown here."
    ),
    "self": "Is the repository of this site, which does not list itself as a project.",
    "upstream-mirror": (
        "Is a fork with no commits of its own on its default branch, so it is not shown here."
    ),
    "docs-only": "Holds documentation and examples with no code, so it is not shown here.",
    "not-reviewed": "Has not been reviewed for this site yet, so it is not shown here.",
}

AUTHORSHIP_ROWS = (
    ("total", "All commits"),
    ("owner", "By the owner"),
    ("agent_authored", "Agent-authored"),
    ("agent_coauthored", "Owner commits with an agent co-author"),
    ("bot", "Bots"),
    ("upstream", "Upstream history in forks"),
    ("other", "Other authors"),
)


SECURITY_TXT_DAYS = 180
SECURITY_TXT_PATH = "/.well-known/security.txt"
DISCLOSURE_HEADING = "You can report a security problem privately"
DISCLOSURE_TEXT = (
    "If you find a security problem in this site, please report it through GitHub private "
    "vulnerability reporting on the site's repository rather than in a public issue. The same "
    "address is published in this site's security.txt file."
)
DISCLOSURE_CONTACT_LABEL = "Report a vulnerability privately"
DISCLOSURE_FILE_LABEL = "security.txt"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

DIAGRAM_HEADING = "Connections are drawn by zone, with the vendor cloud boundary marked"
CONTROLS_HEADING = "The matrix lists the controls detected in each shown repository"


def private_reporting(ctx: Context) -> bool:
    """True only when site.toml sets [security] private_reporting = true."""
    security = ctx.site.get("security")
    return isinstance(security, dict) and security.get("private_reporting") is True


def security_contact(ctx: Context) -> str | None:
    """The private advisory URL of the site repository, or None when it is not an allowed link."""
    person = ctx.site["person"]
    url = f"https://github.com/{person['handle']}/{person['site_repo']}/security/advisories/new"
    return url if markup.link_allowed(url) else None


def security_expires(ctx: Context) -> str | None:
    """collected_at plus SECURITY_TXT_DAYS as RFC 3339 UTC, or None when collected_at is bad."""
    stamp = ctx.facts.get("collected_at")
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None
    except (AttributeError, ValueError):
        parsed = None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    expires = parsed.astimezone(UTC) + timedelta(days=SECURITY_TXT_DAYS)
    return expires.strftime(TIME_FORMAT)


def security_txt(ctx: Context) -> str | None:
    """The text of /.well-known/security.txt, or None when it cannot be built."""
    contact, expires = security_contact(ctx), security_expires(ctx)
    if contact is None or expires is None:
        return None
    base = ctx.site["person"]["site_url"].rstrip("/")
    lines = (
        f"Contact: {contact}",
        f"Expires: {expires}",
        "Preferred-Languages: en",
        f"Canonical: {base}{SECURITY_TXT_PATH}",
        f"Policy: {base}/security.html#disclosure",
    )
    return "\n".join(lines) + "\n"


def disclosure_html(ctx: Context) -> str:
    contact = security_contact(ctx)
    if not private_reporting(ctx) or contact is None:
        return ""
    links = (
        f'<p class="actions"><a href="{esc(contact)}">{esc(DISCLOSURE_CONTACT_LABEL)}</a> '
        f'<a href="{esc(SECURITY_TXT_PATH)}">{esc(DISCLOSURE_FILE_LABEL)}</a></p>'
    )
    inner = f"<p>{esc(DISCLOSURE_TEXT)}</p>\n{links}"
    return section("disclosure", esc(DISCLOSURE_HEADING), inner, "Report a problem")


def definitions_html() -> str:
    items = "".join(
        f'<dt class="status status-{key}"><span aria-hidden="true">{symbol}</span> '
        f"{esc(label)}</dt><dd>{esc(text)}</dd>"
        for key, (label, symbol, text) in STATUS_INFO.items()
    )
    heading = "Each status defines what a claim does and does not guarantee"
    return section("statuses", heading, f'<dl class="legend">{items}</dl>', "Statuses", wide=True)


def register_html(ctx: Context) -> str:
    blocks = []
    for family, title in CONTROL_FAMILIES:
        items = [
            claim_item(ctx, slug, project, claim, scope=True)
            for slug, project, claim in family_claims(ctx, family)
        ]
        if items:
            blocks.append(
                f'<h3 id="register-{family}">{esc(title)}</h3>\n<ul class="claims">\n'
                + "\n".join(items)
                + "\n</ul>"
            )
    if not blocks:
        return section("register", "Claims register", "<p>No claims.</p>")
    heading = "Every claim is listed under the control it concerns"
    body = "\n".join([register_map_html(ctx), *blocks])
    return section("register", heading, body, "Register", wide=True)


def threat_models(ctx: Context) -> list[tuple[Project, dict[str, Any]]]:
    return [
        (project, doc)
        for _, project in shown(ctx.projects)
        for doc in project.get("docs", [])
        if THREAT_MODEL in doc["label"].lower()
    ]


def threat_html(ctx: Context) -> str:
    items = "".join(
        f'<li><span class="project-name">{esc(project["title"])}</span> '
        f"{link(blob_url(ctx, project, doc['path']), esc(doc['label']))}</li>"
        for project, doc in threat_models(ctx)
    )
    empty = "<p>No threat models are published yet.</p>"
    inner = f'<ul class="threats">{items}</ul>' if items else empty
    heading = (
        "Threat models are linked from the projects that publish them" if items else "Threat models"
    )
    return section("threat-models", heading, inner, "Threat models")


def matrix_cell(value: object) -> str:
    if value is True:
        symbol, word, cls = "✓", "Yes", "ctl-yes"
    elif value is False:
        symbol, word, cls = "✗", "No", "ctl-no"
    else:
        symbol, word, cls = "–", "Not applicable", "ctl-na"
    hidden = f'<span class="visually-hidden">{word}</span>'
    return f'<td class="{cls}"><span aria-hidden="true">{symbol}</span>{hidden}</td>'


def matrix_html(ctx: Context) -> str:
    heads = "".join(f'<th scope="col">{esc(label)}</th>' for _, label in MATRIX_COLUMNS)
    rows = []
    for _, project in shown(ctx.projects):
        controls = as_dict(repo_facts(ctx, project).get("controls"))
        if not controls:
            continue
        cells = "".join(matrix_cell(controls.get(key)) for key, _ in MATRIX_COLUMNS)
        name = link(
            repo_url(ctx, project),
            f'{esc(project["title"])}<span class="visually-hidden"> repository on GitHub</span>',
        )
        rows.append(f'<tr><th scope="row">{name}</th>{cells}</tr>')
    if not rows:
        return section("controls", "Repository controls", "<p>No controls were collected.</p>")
    table = (
        '<table class="matrix">\n<caption>Controls detected in each shown repository</caption>\n'
        f'<thead><tr><th scope="col">Project</th>{heads}</tr></thead>\n'
        f"<tbody>\n{chr(10).join(rows)}\n</tbody>\n</table>"
    )
    supply = supply_line(ctx)
    lead = f'<p class="supply">{supply}</p>\n' if supply else ""
    return section("controls", CONTROLS_HEADING, lead + table, "Controls", wide=True)


def security_page(ctx: Context) -> str:
    figure = section(
        "diagram", DIAGRAM_HEADING, diagram_html(ctx, "all"), "Connections", wide=True
    )
    intro = (
        '<section aria-labelledby="top">\n<h1 id="top">Security claims and their evidence</h1>\n'
        "<p>Each claim has one status. A claim is marked Enforced only when a code path and a "
        "named test both resolve at the pinned commit; everything else says what it is not. The "
        '<a href="/method.html">method page</a> says how the facts are collected.</p>\n'
        "</section>"
    )
    sections = [
        definitions_html(), register_html(ctx), threat_html(ctx), matrix_html(ctx), figure,
        disclosure_html(ctx),
    ]  # fmt: skip
    parts = [intro, toc_html(sections), *sections]
    description = "Security claims for each project, with their status, code, tests and controls."
    return page(
        ctx,
        "Security claims, tests and controls",
        esc(description),
        "/security.html",
        "\n".join(p for p in parts if p),
    )


def authorship_html(ctx: Context) -> str:
    if ctx.site["ai"]["disclosure"] == "off":
        return ""
    totals: dict[str, int] = {}
    for _, project in shown(ctx.projects):
        commits = as_dict(repo_facts(ctx, project).get("commits"))
        for key, _ in AUTHORSHIP_ROWS:
            if is_count(commits.get(key)):
                totals[key] = totals.get(key, 0) + commits[key]
    if not totals:
        return ""
    rows = "".join(
        f'<tr><th scope="row">{esc(label)}</th><td>{num(totals[key])}</td></tr>'
        for key, label in AUTHORSHIP_ROWS
        if key in totals
    )
    text = (
        "<p>Commits are classified by author name patterns. Only counts are published, never "
        "names or addresses.</p>"
    )
    caption = "<caption>Commits across shown repositories</caption>"
    table = f"<table>\n{caption}\n<tbody>{rows}</tbody>\n</table>"
    heading = "Commit authorship is counted by author name pattern"
    return section("authorship", heading, text + "\n" + table, "Authorship")


def selection_html(ctx: Context) -> str:
    repos = {p["repo"] for _, p in shown(ctx.projects)}
    text = (
        f"<p>Every public, non-archived repository is either shown ({num(len(repos))} of them) "
        f"or listed here as excluded ({num(len(ctx.excluded))}) with a reason.</p>"
    )
    rows = "".join(
        f'<tr><th scope="row"><code>{esc(e["name"])}</code></th>'
        f'<td>{esc(REASON_TEXT[e["reason"]])} <code>{esc(e["reason"])}</code></td></tr>'
        for e in sorted(ctx.excluded, key=lambda e: e["name"].lower())
    )
    table = (
        '<table>\n<caption>Excluded repositories</caption>\n<thead><tr><th scope="col">Repository'
        f'</th><th scope="col">Reason</th></tr></thead>\n<tbody>{rows}</tbody>\n</table>'
        if rows
        else ""
    )
    heading = "Every public, non-archived repository is shown or excluded with a reason"
    return section("selection", heading, text + "\n" + table, "Selection")


def verify_html(ctx: Context) -> str:
    person = ctx.site["person"]
    repo = f"{person['handle']}/{person['site_repo']}"
    site_url = person["site_url"].rstrip("/")
    unsafe = r"'^/|\\|:|(^|/)\.\.(/|$)'"
    commands = (
        f"curl -fsSO {site_url}/SHA256SUMS &&\n"
        f"gh attestation verify SHA256SUMS --repo {repo} \\\n"
        f"  --signer-workflow {repo}/.github/workflows/deploy.yml \\\n"
        "  --source-ref refs/heads/main \\\n"
        "  --deny-self-hosted-runners &&\n"
        f"! awk '{{print $2}}' SHA256SUMS | grep -Eq {unsafe} &&\n"
        "(awk '{print $2}' SHA256SUMS | while read -r f; do\n"
        f'  curl -fsS --create-dirs -o "$f" "{site_url}/$f" || exit 1\n'
        "done) &&\n"
        "sha256sum -c SHA256SUMS"
    )
    text = (
        "<p>The file <code>SHA256SUMS</code> lists the hash of every other file on the site and "
        "carries a build provenance attestation. Download it, verify the attestation, fetch "
        "every file it lists, then check the files against it.</p>\n"
        "<p>Run the commands in an empty folder with a signed-in <code>gh</code> CLI. Each step "
        "runs only if the one before it passed. A listed path that starts with <code>/</code>, "
        "contains a backslash or a colon, or has a <code>..</code> component is refused before "
        "anything is fetched, and the fetch loop runs in a subshell, so a failed fetch stops "
        "the recipe without closing your shell. A pass "
        "proves these bytes came from <code>deploy.yml</code> on the <code>main</code> branch, "
        "built on GitHub-hosted runners. It does not prove that the prose is true; the claims "
        "register covers that.</p>"
    )
    inner = f"{text}\n<pre><code>{esc(commands)}</code></pre>"
    heading = "Anyone can verify the published files against a signed hash list"
    return section("verify", heading, inner, "Verify")


POSTURE_HEADING = (
    "The build enforces the page policy, and GitHub Pages limits what a static site can send"
)


def posture_list(title: str, items: list[str]) -> str:
    lis = "".join(f"<li>{item}</li>" for item in items)
    return f"<h3>{title}</h3>\n<ul>{lis}</ul>"


def posture_html() -> str:
    csp = esc(htmlrules.CSP_VALUE)
    referrer = esc(htmlrules.REFERRER_VALUE)
    intro = (
        f"<p>Every page carries its Content Security Policy in a meta tag: <code>{csp}</code>. "
        f"The referrer policy is <code>{referrer}</code>. Both come from the same constants the "
        "post-build gate checks, so this page cannot describe a policy the build does not "
        "enforce.</p>\n"
        "<p>The directive <code>default-src 'none'</code> blocks scripts, connections, frames, "
        "objects, workers and manifests, because no later directive allows them. Styles, images "
        "and fonts are allowed only from this site. The directives <code>base-uri</code> and "
        "<code>form-action</code> are set explicitly because <code>default-src</code> does not "
        "cover them.</p>"
    )
    checks = posture_list(
        "What the gates and continuous integration check",
        [
            "<code>NO-SCRIPT</code> fails the build if a page has a script element, an event "
            "handler attribute, a style attribute or a cross-origin source.",
            "<code>CSP</code> fails the build if a page's policy or referrer meta tag differs "
            "from the values above.",
            "<code>FONT-HASH</code> fails the build if a font file does not match its recorded "
            "hash.",
            "<code>OG-IMAGE</code> fails the build if a share image does not match its recorded "
            "hash or the share card size.",
            "<code>INTERNAL-LINK</code> fails the build if an internal link or source does not "
            "resolve to a file in the output.",
            "The continuous integration workflow builds the site a second time and compares "
            "the two outputs byte for byte. The deploy workflow does not repeat that step.",
        ],
    )
    workflows = posture_list(
        "What every workflow follows",
        [
            "Every action is pinned to a full commit hash.",
            "Top-level permissions are empty, and every job states its own permissions.",
            "Checkout does not persist credentials.",
            "Dependabot proposes updates for the pinned actions.",
        ],
    )
    limits = posture_list(
        "What GitHub Pages does not let this site do",
        [
            "Pages sends no <code>Content-Security-Policy</code> header, so the policy is a "
            "meta tag. The directives <code>frame-ancestors</code>, <code>report-uri</code> "
            "and <code>sandbox</code> only work in a header, so they are unavailable and "
            "another site can frame these pages.",
            "Pages sends no <code>Strict-Transport-Security</code> header for this site. "
            "Plain http requests get a permanent redirect to https.",
            "Pages sends no <code>X-Content-Type-Options</code> or "
            "<code>Permissions-Policy</code> header.",
            "Pages sends <code>Access-Control-Allow-Origin: *</code> on every response.",
        ],
    )
    inner = "\n".join([intro, checks, workflows, limits])
    return section("site-posture", POSTURE_HEADING, inner, "Site policy")


def method_page(ctx: Context) -> str:
    items = "".join(
        f"<dt>{esc(e['term'])}</dt><dd>{ctx.prose(e['text'], 'content/site.toml')}</dd>"
        for e in ctx.site["copy"]["method"]
    )
    intro = (
        '<section aria-labelledby="top">\n<h1 id="top">Method</h1>\n'
        f'<dl class="spec">{items}</dl>\n</section>'
    )
    sections = [authorship_html(ctx), selection_html(ctx), verify_html(ctx), posture_html()]
    parts = [intro, toc_html(sections), *sections]
    description = "How the facts on this site are collected, counted and verified."
    return page(
        ctx,
        "How the facts on this site are collected",
        esc(description),
        "/method.html",
        "\n".join(p for p in parts if p),
    )

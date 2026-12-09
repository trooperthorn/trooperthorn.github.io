"""The security page and the method page."""

from typing import Any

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
    is_count,
    link,
    num,
    page,
    repo_facts,
    repo_url,
    section,
    shown,
)
from sitelib.render_project import as_dict, claim_item

AUTHORSHIP_ROWS = (
    ("total", "All commits"),
    ("owner", "By the owner"),
    ("agent_authored", "Agent-authored"),
    ("agent_coauthored", "Owner commits with an agent co-author"),
    ("bot", "Bots"),
    ("upstream", "Upstream history in forks"),
    ("other", "Other authors"),
)


DIAGRAM_HEADING = "Connections are drawn by zone, with the vendor cloud boundary marked"
CONTROLS_HEADING = "The matrix lists the controls detected in each shown repository"


def definitions_html() -> str:
    items = "".join(
        f'<dt class="status status-{key}"><span aria-hidden="true">{symbol}</span> '
        f"{esc(label)}</dt><dd>{esc(text)}</dd>"
        for key, (label, symbol, text) in STATUS_INFO.items()
    )
    heading = "Each status defines what a claim does and does not guarantee"
    return section("statuses", heading, f'<dl class="legend">{items}</dl>')


def register_html(ctx: Context) -> str:
    blocks = []
    for family, title in CONTROL_FAMILIES:
        items = [
            claim_item(ctx, slug, project, claim, scope=True)
            for slug, project in shown(ctx.projects)
            for claim in project.get("claim", [])
            if claim.get("control") == family
        ]
        if items:
            blocks.append(
                f'<h3>{esc(title)}</h3>\n<ul class="claims">\n' + "\n".join(items) + "\n</ul>"
            )
    if not blocks:
        return section("register", "Claims register", "<p>No claims.</p>")
    heading = "Every claim is listed under the control it concerns"
    return section("register", heading, "\n".join(blocks))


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
    return section("threat-models", heading, inner)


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
        name = link(repo_url(ctx, project), esc(project["title"]))
        rows.append(f'<tr><th scope="row">{name}</th>{cells}</tr>')
    if not rows:
        return section("controls", "Repository controls", "<p>No controls were collected.</p>")
    table = (
        '<table class="matrix">\n<caption>Controls detected in each shown repository</caption>\n'
        f'<thead><tr><th scope="col">Project</th>{heads}</tr></thead>\n'
        f"<tbody>\n{chr(10).join(rows)}\n</tbody>\n</table>"
    )
    return section("controls", CONTROLS_HEADING, table)


def security_page(ctx: Context) -> str:
    figure = (
        '<section class="security-diagram" aria-labelledby="diagram-h">\n'
        f'<h2 id="diagram-h">{DIAGRAM_HEADING}</h2>\n'
        f'{diagram_html(ctx, "all")}\n</section>'
    )
    intro = (
        '<section aria-labelledby="top">\n<h1 id="top">Security claims and their evidence</h1>\n'
        "<p>Each claim has one status. A claim is marked Enforced only when a code path and a "
        "named test both resolve at the pinned commit; everything else says what it is not.</p>\n"
        "</section>"
    )
    parts = [
        intro, definitions_html(), figure, register_html(ctx), threat_html(ctx), matrix_html(ctx),
    ]  # fmt: skip
    description = "Security claims for each project, with their status, code, tests and controls."
    return page(
        ctx,
        "Security claims, tests and controls",
        esc(description),
        "/security.html",
        "\n".join(parts),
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
    return section("authorship", heading, text + "\n" + table)


def selection_html(ctx: Context) -> str:
    repos = {p["repo"] for _, p in shown(ctx.projects)}
    text = (
        f"<p>Every public, non-archived repository is either shown ({num(len(repos))} of them) "
        f"or listed here as excluded ({num(len(ctx.excluded))}) with a reason.</p>"
    )
    rows = "".join(
        f'<tr><th scope="row"><code>{esc(e["name"])}</code></th><td>{esc(e["reason"])}</td></tr>'
        for e in sorted(ctx.excluded, key=lambda e: e["name"].lower())
    )
    table = (
        '<table>\n<caption>Excluded repositories</caption>\n<thead><tr><th scope="col">Repository'
        f'</th><th scope="col">Reason</th></tr></thead>\n<tbody>{rows}</tbody>\n</table>'
        if rows
        else ""
    )
    heading = "Every public, non-archived repository is shown or excluded with a reason"
    return section("selection", heading, text + "\n" + table)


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
    limits = (
        "<p>GitHub Pages sends no custom response headers, so the Content Security Policy is "
        "set with a meta tag and the <code>frame-ancestors</code> directive cannot be used.</p>"
    )
    inner = f"{text}\n<pre><code>{esc(commands)}</code></pre>\n{limits}"
    heading = "Anyone can verify the published files against a signed hash list"
    return section("verify", heading, inner)


def collection_html(ctx: Context) -> str:
    text = (
        "<p>A collector reads the public default branch of each shown repository, counts what "
        'it finds and writes <a href="/facts.json">facts.json</a>. No number on the site is '
        "typed by hand, and each claim links to its code and test at a pinned commit.</p>"
    )
    return section("collection", "Facts are counted from the public default branch", text)


def method_page(ctx: Context) -> str:
    paragraphs = "\n".join(
        f"<p>{ctx.prose(t, 'content/site.toml')}</p>" for t in ctx.site["copy"]["method"]
    )
    intro = f'<section aria-labelledby="top">\n<h1 id="top">Method</h1>\n{paragraphs}\n</section>'
    parts = [
        intro, collection_html(ctx), authorship_html(ctx), selection_html(ctx), verify_html(ctx),
    ]  # fmt: skip
    description = "How the facts on this site are collected, counted and verified."
    return page(
        ctx,
        "How the facts on this site are collected",
        esc(description),
        "/method.html",
        "\n".join(p for p in parts if p),
    )

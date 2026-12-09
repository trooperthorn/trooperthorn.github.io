"""Hero trust-boundary diagram: a model from project transports, an HTML panel and a text table.

The panel is plain HTML with classes only (no style attributes, no scripts) so the CSP holds.
Nothing is placed by hand: every list is built from the model in a fixed order.
"""

import html
import re
from typing import Any
from urllib.parse import quote

Project = dict[str, Any]
Node = dict[str, Any]
Edge = dict[str, Any]
Model = dict[str, Any]

ZONES = (
    ("devices", "Devices"),
    ("host", "Home Assistant host"),
    ("lan", "LAN"),
    ("cloud", "Vendor cloud"),
)
KIND_ZONE = {
    "serial": "devices", "ble": "devices", "internal": "host",
    "lan_tcp": "lan", "lan_udp": "lan", "cloud_https": "cloud",
}  # fmt: skip
KIND_LABELS = {
    "serial": "Serial", "ble": "Bluetooth LE", "lan_tcp": "LAN TCP", "lan_udp": "LAN UDP",
    "cloud_https": "Cloud HTTPS", "internal": "Internal",
    "hacs": "Code delivery (HACS)", "attested": "Code delivery (attested)",
}  # fmt: skip
DELIVERY_KINDS = ("hacs", "attested")
HACS_LABEL = "HACS: code, unsigned"
ATTESTED_LABEL = "App image: attested"
HACS_PATH = "hacs.json"
HACS_KINDS = ("integration", "card")
TIER_RANK = {"featured": 0, "table": 1, "footnote": 2}
CAPTION = (
    "Each connection is listed once under its type; the text version gives every connection "
    "with its detail."
)
OUTSIDE_KINDS = ("serial", "ble", "lan_tcp", "lan_udp", "cloud_https")
KIND_WORDS = {
    "serial": "Serial", "ble": "Bluetooth LE", "lan_tcp": "LAN TCP", "lan_udp": "LAN UDP",
    "cloud_https": "HTTPS to vendor cloud",
}  # fmt: skip
SECTION_TITLES = {
    "serial": "Serial (RS-232, USB-serial)", "ble": "Bluetooth LE", "lan_tcp": "LAN, TCP",
    "lan_udp": "LAN, UDP", "cloud_https": "HTTPS to vendor clouds",
}  # fmt: skip
COUNT_WORDS = {
    "serial": "serial", "ble": "BLE", "lan_tcp": "TCP", "lan_udp": "UDP", "cloud_https": "HTTPS",
}  # fmt: skip
NO_COMBO_TITLE = "No outside connection declared"
PROJECT_TAGS = {"app": "app", "card": "card"}
SR_COMMA = '<span class="visually-hidden">, </span>'


def counted(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def count_chip(visual: str, spoken: str) -> str:
    """A count: the visual text is hidden from screen readers, the spoken text is read instead."""
    return (
        f'<span class="pd-count"><span aria-hidden="true">{visual}</span>'
        f'<span class="visually-hidden">, {spoken}</span></span>'
    )


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


# ----- model ---------------------------------------------------------------------------


def in_scope(projects: dict[str, Project], scope: str) -> list[tuple[str, Project]]:
    """Projects in scope ('featured' or 'all') as (slug, project), by tier, order and slug."""
    chosen = [
        (slug, p) for slug, p in projects.items() if scope == "all" or p.get("tier") == "featured"
    ]
    return sorted(
        chosen, key=lambda i: (TIER_RANK.get(i[1].get("tier"), 3), i[1].get("order", 0), i[0])
    )


def repo_facts(facts: dict[str, Any], project: Project) -> dict[str, Any]:
    repos = facts.get("repos")
    found = repos.get(project.get("repo")) if isinstance(repos, dict) else None
    return found if isinstance(found, dict) else {}


def is_hacs(facts: dict[str, Any], project: Project) -> bool:
    paths = repo_facts(facts, project).get("paths")
    return (
        project.get("kind") in HACS_KINDS
        and isinstance(paths, dict)
        and paths.get(HACS_PATH) is True
    )


def is_attested(facts: dict[str, Any], project: Project) -> bool:
    release = repo_facts(facts, project).get("release")
    return (
        project.get("kind") == "app"
        and isinstance(release, dict)
        and release.get("attested") is True
    )


class Builder:
    """Collects nodes and edges for one model."""

    def __init__(self) -> None:
        self.nodes: list[Node] = []
        self.edges: list[Edge] = []

    def node(self, key: str, zone: str, label: str) -> str:
        """Reuse a node with the same key, or the same zone and label in any letter case."""
        for existing in self.nodes:
            same_label = str(existing["label"]).casefold() == label.casefold()
            if existing["key"] == key or (existing["zone"] == zone and same_label):
                return str(existing["id"])
        ident = f"n{len(self.nodes)}"
        self.nodes.append({"id": ident, "key": key, "zone": zone, "label": label})
        return ident

    def edge(
        self, kind: str, src: str, dst: str, label: str, slugs: list[str], aux: bool = False
    ) -> None:
        ident = f"e{len(self.edges)}"
        self.edges.append(
            {"id": ident, "kind": kind, "src": src, "dst": dst, "label": label,
             "projects": slugs, "aux": aux}
        )  # fmt: skip


def source_node(project: Project) -> tuple[str, str, str]:
    """Key, zone and label of the node a project's transports leave from."""
    kind = project.get("kind")
    if kind == "app":
        return "app", "host", "App container"
    if kind == "card":
        return "browser", "lan", "Browser (dashboard cards)"
    return "core", "host", "Home Assistant Core"


REACH_ZONES = {"devices": "devices", "lan": "LAN", "cloud": "vendor cloud"}
REACH_WORDS = {
    "serial": "serial", "ble": "Bluetooth LE", "lan_tcp": "TCP", "lan_udp": "UDP",
    "cloud_https": "HTTPS",
}  # fmt: skip


AUX_REACH_LABEL = "optional or auxiliary"


def zone_words(transports: list[Any]) -> str:
    """Zone groups such as "LAN (TCP, UDP)" in diagram order, for the given transports."""
    kinds = {str(t.get("kind")) for t in transports}
    parts = []
    for zone, _ in ZONES:
        words = [
            REACH_WORDS[kind] for kind in REACH_WORDS if kind in kinds and KIND_ZONE[kind] == zone
        ]
        if words:
            parts.append(f"{REACH_ZONES[zone]} ({', '.join(words)})")
    return ", ".join(parts)


def reach_summary(project: Project) -> str:
    """Where a project's main (non-aux) transports reach, by zone in diagram order.

    Aux transports, internal transports, unknown kinds and transports that opt out with
    `reach = false` are left out; empty means nothing to show.
    """
    shown = [t for t in project.get("transports", []) if t.get("reach") is not False]
    return zone_words([t for t in shown if t.get("aux") is not True])


def reach_aux_summary(project: Project) -> str:
    """The same grouping for aux transports (optional or auxiliary paths) that are not opted out."""
    shown = [t for t in project.get("transports", []) if t.get("reach") is not False]
    return zone_words([t for t in shown if t.get("aux") is True])


def reach_line(project: Project) -> str:
    """The home page Reaches line text: main part, then the secondary aux part; or empty."""
    main, aux = reach_summary(project), reach_aux_summary(project)
    if main and aux:
        return f"Reaches: {main}; {AUX_REACH_LABEL}: {aux}"
    if main:
        return f"Reaches: {main}"
    if aux:
        return f"Reaches, {AUX_REACH_LABEL}: {aux}"
    return ""


def add_transports(builder: Builder, items: list[tuple[str, Project]]) -> None:
    for slug, project in items:
        src = builder.node(*source_node(project))
        for transport in project.get("transports", []):
            kind = str(transport["kind"])
            far = str(transport["to"])
            zone = KIND_ZONE.get(kind, "lan")
            dst = builder.node(f"to:{zone}:{far}", zone, far)
            label = str(transport.get("label") or far)
            builder.edge(kind, src, dst, label, [slug], transport.get("aux") is True)


def add_delivery(builder: Builder, items: list[tuple[str, Project]], facts: dict[str, Any]) -> None:
    hacs = [slug for slug, p in items if is_hacs(facts, p)]
    attested = [slug for slug, p in items if is_attested(facts, p)]
    if hacs:
        github = builder.node("github", "cloud", "GitHub")
        core = builder.node("core", "host", "Home Assistant Core")
        builder.edge("hacs", github, core, HACS_LABEL, hacs)
    if attested:
        github = builder.node("github", "cloud", "GitHub")
        app = builder.node("app", "host", "App container")
        builder.edge("attested", github, app, ATTESTED_LABEL, attested)


def model(projects: dict[str, Project], facts: dict[str, Any], scope: str) -> Model:
    """Zones, nodes and edges for the projects in scope ('featured' or 'all')."""
    items = in_scope(projects, scope)
    builder = Builder()
    builder.node("core", "host", "Home Assistant Core")
    if any(p.get("kind") == "card" for _, p in items):
        builder.node("browser", "lan", "Browser (dashboard cards)")
    add_transports(builder, items)
    add_delivery(builder, items, facts)
    zones = [
        {"id": zone, "label": label, "nodes": [n["id"] for n in builder.nodes if n["zone"] == zone]}
        for zone, label in ZONES
    ]
    return {"scope": scope, "zones": zones, "nodes": builder.nodes, "edges": builder.edges}


# ----- text fallback -------------------------------------------------------------------


def slug_class(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "-", value.lower())


def edge_row(edge: Edge, nodes: dict[str, Node]) -> str:
    src, dst = nodes[edge["src"]], nodes[edge["dst"]]
    far_zone = dict(ZONES).get(dst["zone"], dst["zone"])
    note = "Not implied by the manifest" if edge["aux"] else ""
    return (
        "<tr>"
        f'<th scope="row" data-label="From">{esc(src["label"])}</th>'
        f'<td data-label="To">{esc(dst["label"])}</td>'
        f'<td data-label="Kind" class="edge-kind-{slug_class(edge["kind"])}">'
        f"{esc(KIND_LABELS.get(edge['kind'], edge['kind']))}</td>"
        f'<td data-label="Label">{esc(edge["label"])}</td>'
        f'<td data-label="Far end in">{esc(far_zone)}</td>'
        f'<td data-label="Projects">{esc(", ".join(edge["projects"]))}</td>'
        f'<td data-label="Note">{esc(note)}</td></tr>'
    )


def edge_table(mdl: Model, css_class: str) -> str:
    """A table with a row for every edge, in words."""
    nodes = {n["id"]: n for n in mdl["nodes"]}
    rows = "\n".join(edge_row(edge, nodes) for edge in mdl["edges"])
    head = "".join(
        f'<th scope="col">{label}</th>'
        for label in ("From", "To", "Kind", "Label", "Far end in", "Projects", "Note")
    )
    body = rows or '<tr><td colspan="7" data-label="Note">No connections are declared.</td></tr>'
    return (
        f'<table class="{css_class}">\n<caption>Every connection in the diagram. The trust '
        "boundary lies between the LAN and the vendor cloud.</caption>\n"
        f"<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody>\n</table>"
    )


def text_table(mdl: Model) -> str:
    """A <details> element with a table that lists every edge in words."""
    return (
        '<details class="diagram-table">\n<summary>Text version of the diagram</summary>\n'
        f"{edge_table(mdl, 'stack')}\n</details>"
    )


# ----- panel ---------------------------------------------------------------------------


def line_sample(kind: str) -> str:
    return f'<span class="pd-line pd-line-{slug_class(kind)}" aria-hidden="true"></span>'


def project_name(slug: str, projects: dict[str, Project]) -> str:
    """The project title, linked to its page when it has one (featured or promoted)."""
    project = projects.get(slug, {})
    title = esc(project.get("title", slug))
    if project.get("tier") == "featured":
        return f'<a href="/projects/{esc(quote(slug))}.html">{title}</a>'
    return title


def user_item(slug: str, aux: bool, projects: dict[str, Project]) -> str:
    optional = f'{SR_COMMA} <span class="pd-opt">optional</span>' if aux else ""
    return f"<li>{project_name(slug, projects)}{optional}</li>"


def ends_list(edges: list[Edge], nodes: dict[str, Node], projects: dict[str, Project]) -> str:
    """ul.pd-ends: one li per far end (most transports first, then name), one user per edge."""
    by_end: dict[str, list[Edge]] = {}
    for edge in edges:
        by_end.setdefault(edge["dst"], []).append(edge)
    ordered = sorted(
        by_end.items(),
        key=lambda item: (-len(item[1]), str(nodes[item[0]]["label"]).casefold(), item[0]),
    )
    items = []
    for dst, group in ordered:
        users = "".join(
            user_item(slug, edge["aux"], projects) for edge in group for slug in edge["projects"]
        )
        far = esc(nodes[dst]["label"])
        items.append(f'<li><span class="pd-far">{far}</span><ul class="pd-users">{users}</ul></li>')
    return f'<ul class="pd-ends">{"".join(items)}</ul>'


def edge_users(edges: list[Edge]) -> int:
    return sum(len(edge["projects"]) for edge in edges)


def connection_section(
    kind: str, edges: list[Edge], nodes: dict[str, Node], projects: dict[str, Project], prefix: str,
    top: int = 3,
) -> str:  # fmt: skip
    ident = f"{prefix}-{kind.replace('_', '-')}-h"
    h = top + 1
    n = edge_users(edges)
    count = count_chip(f"{n} × {COUNT_WORDS[kind]}", counted(n, "connection"))
    return (
        f'<div class="pd-conn pd-conn-{kind}">'
        f'<h{h} id="{ident}" class="pd-h-conn">{line_sample(kind)}'
        f'<span class="pd-title">{esc(SECTION_TITLES[kind])}</span>{count}</h{h}>'
        f"{ends_list(edges, nodes, projects)}</div>"
    )


def zone_section(
    zone: str, label: str, kinds: tuple[str, ...], by_kind: dict[str, list[Edge]],
    nodes: dict[str, Node], projects: dict[str, Project], prefix: str, top: int = 3,
) -> str:  # fmt: skip
    """A zone with one section per kind that has transports; empty when there are none."""
    ident = f"{prefix}-{zone}-h"
    sections = "".join(
        connection_section(k, by_kind[k], nodes, projects, prefix, top)
        for k in kinds
        if by_kind.get(k)
    )
    if not sections:
        return ""
    return (
        f'<div class="pd-zone pd-{zone}">'
        f'<h{top} id="{ident}" class="pd-h-zone">{esc(label)}</h{top}>{sections}</div>'
    )


def combo_kinds(project: Project) -> tuple[str, ...]:
    """Outside connection kinds a project declares, in fixed order; `reach = false` still counts."""
    declared = {t.get("kind") for t in project.get("transports", [])}
    return tuple(k for k in OUTSIDE_KINDS if k in declared)


def combo_html(kinds: tuple[str, ...], items: list[tuple[str, Project]]) -> str:
    projects = dict(items)
    title = " + ".join(KIND_WORDS[k] for k in kinds) if kinds else NO_COMBO_TITLE
    samples = "".join(line_sample(k) for k in kinds)
    names = "".join(
        f"<li>{project_name(slug, projects)}"
        + (
            f'{SR_COMMA} <span class="pd-tag">{PROJECT_TAGS[p["kind"]]}</span>'
            if p.get("kind") in PROJECT_TAGS
            else ""
        )
        + "</li>"
        for slug, p in sorted(items, key=lambda i: (str(i[1].get("title", i[0])).casefold(), i[0]))
    )
    return (
        f'<div class="pd-combo"><p class="pd-h-combo">{samples}'
        f'<span class="pd-title">{esc(title)}</span>'
        f"{count_chip(str(len(items)), counted(len(items), 'project'))}</p>"
        f'<ul class="pd-names">{names}</ul></div>'
    )


def combos_html(items: list[tuple[str, Project]]) -> str:
    groups: dict[tuple[str, ...], list[tuple[str, Project]]] = {}
    for slug, project in items:
        groups.setdefault(combo_kinds(project), []).append((slug, project))
    order = sorted(
        groups,
        key=lambda ks: (not ks, -len(ks), [OUTSIDE_KINDS.index(k) for k in ks]),
    )
    return "".join(combo_html(ks, groups[ks]) for ks in order)


def host_section(
    mdl: Model, items: list[tuple[str, Project]], projects: dict[str, Project], prefix: str,
    top: int = 3,
) -> str:  # fmt: skip
    nodes = {n["id"]: n for n in mdl["nodes"]}
    delivery = [e for e in mdl["edges"] if e["kind"] in DELIVERY_KINDS]
    internal = [e for e in mdl["edges"] if e["kind"] == "internal" and e["src"] != e["dst"]]
    ident = f"{prefix}-host-h"
    parts = [f'<h{top} id="{ident}" class="pd-h-host">Home Assistant host</h{top}>']
    if delivery:
        rows = "".join(
            f"<li>{line_sample(e['kind'])}{esc(e['label'])}, "
            f"into {esc(nodes[e['dst']]['label'])}</li>"
            for e in delivery
        )
        parts.append(f'<ul class="pd-delivery">{rows}</ul>')
    sub = top + 1
    parts.append(
        f'<h{sub} class="pd-sub">Projects, grouped by the connections they make</h{sub}>'
    )
    parts.append(f'<div class="pd-combos">{combos_html(items)}</div>')
    if internal:
        parts.append(
            f'<details class="pd-inside"><summary>Inside the host ({edge_users(internal)} '
            f"connections)</summary>{ends_list(internal, nodes, projects)}</details>"
        )
    return f'<div class="pd-host">{"".join(parts)}</div>'


def panel_html(mdl: Model, projects: dict[str, Project], scope: str, top: int = 3) -> str:
    """The panel: devices, the host with projects grouped by connection types, LAN, cloud.

    DOM order is the reading order of the stacked layout. Self edges are not listed here;
    the text table has every edge. `top` is the heading level of the zones and the host, so
    the panel continues the outline of the page it sits in.
    """
    items = in_scope(projects, scope)
    prefix = f"pd-{scope}"
    nodes = {n["id"]: n for n in mdl["nodes"]}
    by_kind: dict[str, list[Edge]] = {}
    for edge in mdl["edges"]:
        if edge["kind"] in OUTSIDE_KINDS and edge["src"] != edge["dst"]:
            by_kind.setdefault(edge["kind"], []).append(edge)

    def zone(name: str, label: str, kinds: tuple[str, ...]) -> str:
        return zone_section(name, label, kinds, by_kind, nodes, projects, prefix, top)

    boundary = (
        '<div class="pd-boundary" role="separator" aria-label="Trust boundary">'
        "<span>Trust boundary</span></div>"
    )
    parts = [
        zone("devices", "Devices", ("serial", "ble")),
        host_section(mdl, items, projects, prefix, top),
        zone("lan", "LAN", ("lan_tcp", "lan_udp")),
        boundary,
        zone("cloud", "Vendor cloud", ("cloud_https",)),
    ]
    return f'<div class="pd">{"".join(p for p in parts if p)}</div>'


def diagram_html(mdl: Model, projects: dict[str, Project], scope: str, top: int = 3) -> str:
    """The panel and the text table in one figure."""
    body = "\n".join([panel_html(mdl, projects, scope, top), text_table(mdl)])
    caption = f"<figcaption>{esc(CAPTION)}</figcaption>"
    return f'<figure class="diagram-figure">\n{body}\n{caption}\n</figure>'

"""Hero trust-boundary diagram: a model from project transports, SVG variants and a text table.

The SVG uses classes only (no style attributes, no scripts) so the CSP holds. Nothing is
placed by hand: nodes are spaced evenly within their zone in project order.
"""

import html
import re
from typing import Any

Project = dict[str, Any]
Node = dict[str, Any]
Edge = dict[str, Any]
Model = dict[str, Any]
Rect = tuple[float, float, float, float]
Slot = tuple[int, int]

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
KEY_ORDER = ("serial", "ble", "lan_tcp", "lan_udp", "cloud_https", "internal", "hacs", "attested")
KEY_LABELS = {
    "serial": "Serial", "ble": "Bluetooth LE", "lan_tcp": "LAN TCP", "lan_udp": "LAN UDP",
    "cloud_https": "HTTPS to a vendor cloud", "internal": "Inside the host",
    "hacs": "Code delivery, unsigned", "attested": "Code delivery, attested",
}  # fmt: skip
CAPTION = "The text version lists every connection."
HACS_LABEL = "HACS: code, unsigned"
ATTESTED_LABEL = "App image: attested"
HACS_PATH = "hacs.json"
HACS_KINDS = ("integration", "card")
TIER_RANK = {"featured": 0, "table": 1, "footnote": 2}
TITLE = (
    "Trust boundary diagram: how the shown projects reach devices, the local network "
    "and vendor clouds"
)

# Geometry. Wide is 600 wide with four columns and a height computed from the tallest zone;
# narrow is 360 wide with stacked bands.
WIDE_W, WIDE_COL = 600, 150
WIDE_NODE_W, WIDE_NODE_H, WIDE_GAP, WIDE_TOP, WIDE_PAD = 116, 44, 10, 44, 14
NARROW_W, NARROW_NODE_W, NARROW_NODE_H = 360, 160, 52
NARROW_HEADER, NARROW_GAP, NARROW_PAD = 28, 22, 10
NARROW_CENTERS = (95, 265)
WIDE_LINE, NARROW_LINE = 16, 18
EDGE_STEP = 6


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


# ----- geometry ------------------------------------------------------------------------


def wrap(text: str, width: int, max_lines: int = 2) -> list[str]:
    """Greedy word wrap to at most max_lines lines of width characters, ending in '...'."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
    if current:
        lines.append(current)
    lines = [ln if len(ln) <= width else ln[: width - 3] + "..." for ln in lines] or [""]
    if len(lines) > max_lines:
        last = lines[max_lines - 1]
        last = last if len(last) <= width - 3 else last[: width - 3]
        lines = [*lines[: max_lines - 1], last.rstrip() + "..."]
    return lines


def wide_height(mdl: Model) -> int:
    """Height of the wide variant: the tallest zone column plus its header and padding."""
    tallest = max((len(zone["nodes"]) for zone in mdl["zones"]), default=0)
    return WIDE_TOP + max(tallest, 1) * (WIDE_NODE_H + WIDE_GAP) - WIDE_GAP + WIDE_PAD


def place_wide(mdl: Model) -> dict[str, Rect]:
    """Node rectangles for the wide variant: a column per zone, boxes stacked from the top."""
    rects: dict[str, Rect] = {}
    for column, zone in enumerate(mdl["zones"]):
        left = column * WIDE_COL + (WIDE_COL - WIDE_NODE_W) / 2
        for index, ident in enumerate(zone["nodes"]):
            top = WIDE_TOP + index * (WIDE_NODE_H + WIDE_GAP)
            rects[ident] = (left, float(top), WIDE_NODE_W, float(WIDE_NODE_H))
    return rects


def place_narrow(mdl: Model) -> tuple[dict[str, Rect], list[tuple[float, float]], int]:
    """Node rectangles, zone bands (top, bottom) and total height for the narrow variant."""
    rects: dict[str, Rect] = {}
    bands: list[tuple[float, float]] = []
    y = 4.0
    for zone in mdl["zones"]:
        if zone["id"] == "cloud":
            y += NARROW_GAP
        ids = zone["nodes"]
        for index, ident in enumerate(ids):
            row, col = divmod(index, 2)
            alone = col == 0 and index == len(ids) - 1
            centre_x = NARROW_W / 2 if alone else NARROW_CENTERS[col]
            top = y + NARROW_HEADER + row * (NARROW_NODE_H + NARROW_PAD)
            rects[ident] = (centre_x - NARROW_NODE_W / 2, top, NARROW_NODE_W, NARROW_NODE_H)
        rows = (len(ids) + 1) // 2
        bottom = y + NARROW_HEADER + rows * (NARROW_NODE_H + NARROW_PAD)
        bands.append((y, bottom))
        y = bottom + 4
    return rects, bands, int(y)


def drawn_edges(mdl: Model) -> list[Edge]:
    """Edges that are drawn: those whose two ends are different nodes."""
    return [e for e in mdl["edges"] if e["src"] != e["dst"]]


def slots(mdl: Model) -> dict[tuple[str, str], Slot]:
    """For each (edge id, node id) the position among the edges that touch that node."""
    touching: dict[str, list[str]] = {}
    for edge in drawn_edges(mdl):
        for end in (edge["src"], edge["dst"]):
            touching.setdefault(end, []).append(edge["id"])
    return {
        (edge_id, node): (index, len(ids))
        for node, ids in touching.items()
        for index, edge_id in enumerate(ids)
    }


def spread(slot: Slot, extent: float) -> float:
    index, count = slot
    step = min(float(EDGE_STEP), (extent - 8) / max(count, 1))
    return (index - (count - 1) / 2) * step


def endpoints(a: Rect, b: Rect, slot_a: Slot, slot_b: Slot) -> list[float]:
    """Line from rectangle a to rectangle b, leaving the facing sides."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if ay + ah <= by or by + bh <= ay:
        x1, x2 = ax + aw / 2 + spread(slot_a, aw), bx + bw / 2 + spread(slot_b, bw)
        y1, y2 = (ay + ah, by) if ay < by else (ay, by + bh)
        return [x1, y1, x2, y2]
    y1, y2 = ay + ah / 2 + spread(slot_a, ah), by + bh / 2 + spread(slot_b, bh)
    x1, x2 = (ax + aw, bx) if ax < bx else (ax, bx + bw)
    return [x1, y1, x2, y2]


# ----- SVG -----------------------------------------------------------------------------


def fmt(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def text_el(x: float, y: float, text: str, cls: str, extra: str = "") -> str:
    return f'<text class="{cls}" x="{fmt(x)}" y="{fmt(y)}"{extra}>{esc(text)}</text>'


def node_svg(variant: str, node: Node, rect: Rect, line_width: int, line_gap: float) -> str:
    x, y, w, h = rect
    lines = wrap(str(node["label"]), line_width, 2 if h >= 30 else 1)
    first = y + h / 2 - line_gap * (len(lines) - 1) / 2 + line_gap * 0.3
    spans = "".join(
        text_el(x + w / 2, first + i * line_gap, line, "dg-label", ' text-anchor="middle"')
        for i, line in enumerate(lines)
    )
    box = f'<rect class="dg-box" x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}"/>'
    return (
        f'<g id="{variant}-node-{node["id"]}" class="dg-node dg-zone-{esc(node["zone"])}">'
        f"{box}{spans}</g>"
    )


def edge_summary(edge: Edge) -> str:
    return f"{KIND_LABELS.get(edge['kind'], edge['kind'])}: {edge['label']}"


def line_paths(kind: str, path: str, arrow: str = "") -> str:
    """The line path of an edge group, plus the overlay path for the kinds that have one."""
    inner = f'<path class="edge-line" d="{path}"{arrow}/>'
    if kind in ("serial", "cloud_https"):
        inner += f'<path class="edge-extra" d="{path}"/>'
    return inner


def edge_svg(variant: str, edge: Edge, points: list[float], limits: tuple[float, float]) -> str:
    x1, y1, x2, y2 = points
    path = f"M{fmt(x1)} {fmt(y1)}L{fmt(x2)} {fmt(y2)}"
    kind = esc(edge["kind"])
    delivery = edge["kind"] in DELIVERY_KINDS
    arrow = f' marker-end="url(#{variant}-arrow)"' if delivery else ""
    inner = f"<title>{esc(edge_summary(edge))}</title>" + line_paths(edge["kind"], path, arrow)
    if delivery:
        mid_x = min(max((x1 + x2) / 2, limits[0]), limits[1])
        inner += text_el(
            mid_x, (y1 + y2) / 2 - 4, edge["label"], "dg-edge-label", ' text-anchor="middle"'
        )
    return f'<g id="{variant}-edge-{edge["id"]}" class="edge edge-{kind}">{inner}</g>'


def frame(variant: str, width: int, height: int, body: str) -> str:
    return (
        f'<svg id="{variant}" class="diagram diagram-{variant}" xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="{variant}-title">\n'
        f'<title id="{variant}-title">{esc(TITLE)}</title>\n'
        f'<defs><marker id="{variant}-arrow" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto">'
        '<path class="dg-arrowhead" d="M0 0L10 5L0 10z"/></marker></defs>\n'
        f"{body}\n</svg>"
    )


def edges_group(
    variant: str, mdl: Model, rects: dict[str, Rect], limits: tuple[float, float]
) -> str:
    order = slots(mdl)
    parts = []
    for edge in drawn_edges(mdl):
        src, dst = edge["src"], edge["dst"]
        points = endpoints(
            rects[src], rects[dst], order[(edge["id"], src)], order[(edge["id"], dst)]
        )
        parts.append(edge_svg(variant, edge, points, limits))
    return "\n".join(parts)


def nodes_group(variant: str, mdl: Model, rects: dict[str, Rect], width: int, gap: float) -> str:
    by_id = {n["id"]: n for n in mdl["nodes"]}
    return "\n".join(node_svg(variant, by_id[i], r, width, gap) for i, r in rects.items())


def wide_svg(mdl: Model) -> str:
    rects = place_wide(mdl)
    height = wide_height(mdl)
    parts = []
    for column, zone in enumerate(mdl["zones"]):
        x = column * WIDE_COL
        size = f'width="{WIDE_COL - 4}" height="{height - 8}"'
        parts.append(f'<rect class="dg-zone" x="{x + 2}" y="4" {size}/>')
        parts.append(
            text_el(x + WIDE_COL / 2, 24, zone["label"], "dg-zone-label", ' text-anchor="middle"')
        )
    line_x = 3 * WIDE_COL
    ends = f'x1="{line_x}" y1="4" x2="{line_x}" y2="{height - 4}"'
    parts.append(f'<line class="dg-boundary" {ends}/>')
    rotate = f' text-anchor="middle" transform="rotate(-90 {line_x - 6} {height // 2})"'
    parts.append(text_el(line_x - 6, height / 2, "Trust boundary", "dg-boundary-label", rotate))
    parts.append(edges_group("wide", mdl, rects, (60, WIDE_W - 60)))
    parts.append(nodes_group("wide", mdl, rects, WIDE_LINE, 13))
    return frame("wide", WIDE_W, height, "\n".join(parts))


def narrow_svg(mdl: Model) -> str:
    rects, bands, height = place_narrow(mdl)
    parts = []
    for zone, (top, bottom) in zip(mdl["zones"], bands, strict=True):
        parts.append(
            f'<rect class="dg-zone" x="2" y="{fmt(top)}" width="{NARROW_W - 4}" '
            f'height="{fmt(bottom - top)}"/>'
        )
        parts.append(text_el(10, top + 19, zone["label"], "dg-zone-label"))
    line_y = (bands[2][1] + bands[3][0]) / 2
    parts.append(
        f'<line class="dg-boundary" x1="2" y1="{fmt(line_y)}" x2="{NARROW_W - 2}" '
        f'y2="{fmt(line_y)}"/>'
    )
    anchor = ' text-anchor="end"'
    parts.append(text_el(NARROW_W - 8, line_y - 3, "Trust boundary", "dg-boundary-label", anchor))
    parts.append(edges_group("narrow", mdl, rects, (80, NARROW_W - 80)))
    parts.append(nodes_group("narrow", mdl, rects, NARROW_LINE, 17))
    return frame("narrow", NARROW_W, height, "\n".join(parts))


def render_svg(mdl: Model, variant: str) -> str:
    """The inline SVG for 'wide' or 'narrow'."""
    if variant == "wide":
        return wide_svg(mdl)
    if variant == "narrow":
        return narrow_svg(mdl)
    raise ValueError(f"unknown diagram variant: {variant}")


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


def print_table(mdl: Model) -> str:
    """The same table outside <details>, hidden on screen and shown in print.

    A closed <details> does not print, so print.css shows this copy instead. It has no ids.
    """
    return f'<div class="print-only">\n{edge_table(mdl, "print-table")}\n</div>'


def line_key(mdl: Model) -> str:
    """A list with one sample line and a word for each edge kind drawn in the diagram."""
    present = {e["kind"] for e in drawn_edges(mdl)}
    kinds = [k for k in KEY_ORDER if k in present]
    if not kinds:
        return ""
    items = "\n".join(
        f'<li><svg class="dg-key-sample" viewBox="0 0 32 8" aria-hidden="true" focusable="false">'
        f'<g class="edge edge-{k}">{line_paths(k, "M1 4L31 4")}</g></svg>'
        f"<span>{esc(KEY_LABELS[k])}</span></li>"
        for k in kinds
    )
    return f'<ul class="dg-key">\n{items}\n</ul>'


def diagram_html(mdl: Model) -> str:
    """Both SVG variants, a line key, the text table and its print copy in one figure."""
    parts = [
        render_svg(mdl, "wide"), render_svg(mdl, "narrow"), line_key(mdl),
        text_table(mdl), print_table(mdl),
    ]  # fmt: skip
    body = "\n".join(p for p in parts if p)
    caption = f"<figcaption>{esc(CAPTION)}</figcaption>"
    return f'<figure class="diagram-figure">\n{body}\n{caption}\n</figure>'

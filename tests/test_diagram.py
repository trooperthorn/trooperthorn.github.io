"""Hero diagram tests: model, SVG variants, ids, text table and the pages that embed it."""

import contextlib
import io
import re
import shutil
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import build
from sitelib import content, diagram, htmlrules

REPO = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "site_basic"
KINDS = ("serial", "ble", "lan_tcp", "lan_udp", "cloud_https", "internal")


def project(kind: str = "integration", tier: str = "featured", order: int = 1, **extra) -> dict:
    return {"repo": extra.pop("repo", "ha_int_x"), "kind": kind, "tier": tier, "order": order,
            "title": "X", **extra}  # fmt: skip


def facts(repo: str = "ha_int_x", hacs: object = None, attested: object = None) -> dict:
    entry: dict = {"paths": {}, "release": {}}
    if hacs is not None:
        entry["paths"]["hacs.json"] = hacs
    if attested is not None:
        entry["release"]["attested"] = attested
    return {"repos": {repo: entry}}


def transports(*kinds: str) -> list[dict]:
    return [{"kind": k, "to": f"Far {k}"} for k in kinds]


class Ids(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.ids.extend(v for k, v in attrs if k == "id" and v is not None)


def ids_of(markup: str) -> list[str]:
    parser = Ids()
    parser.feed(markup)
    return parser.ids


def full_model(**extra) -> dict:
    items = {"a": project(transports=transports(*KINDS), **extra)}
    return diagram.model(items, facts(), "featured")


class ModelTest(unittest.TestCase):
    def test_every_declared_transport_makes_exactly_one_edge_with_its_class(self):
        mdl = full_model()
        self.assertEqual(sorted(e["kind"] for e in mdl["edges"]), sorted(KINDS))
        svg = diagram.render_svg(mdl, "wide")
        for kind in KINDS:
            self.assertEqual(svg.count(f'class="edge edge-{kind}"'), 1, kind)

    def test_nodes_land_in_the_zone_for_their_kind(self):
        mdl = full_model()
        nodes = {n["id"]: n for n in mdl["nodes"]}
        expected = {"serial": "devices", "ble": "devices", "internal": "host",
                    "lan_tcp": "lan", "lan_udp": "lan", "cloud_https": "cloud"}  # fmt: skip
        for edge in mdl["edges"]:
            self.assertEqual(nodes[edge["dst"]]["zone"], expected[edge["kind"]])
        zones = {z["id"]: z["nodes"] for z in mdl["zones"]}
        for zone, ids in zones.items():
            self.assertTrue(all(nodes[i]["zone"] == zone for i in ids))

    def test_a_transport_to_core_reuses_the_core_node_in_any_letter_case(self):
        items = {
            "a": project("app", transports=[{"kind": "internal", "to": "Home Assistant Core"}]),
            "b": project("app", order=2,
                         transports=[{"kind": "internal", "to": "home assistant core"}]),
        }  # fmt: skip
        mdl = diagram.model(items, facts(), "featured")
        labels = [n["label"].casefold() for n in mdl["nodes"]]
        self.assertEqual(labels.count("home assistant core"), 1)
        core = next(n["id"] for n in mdl["nodes"] if n["key"] == "core")
        self.assertTrue(all(e["dst"] == core for e in mdl["edges"]))

    def test_cards_attach_to_a_browser_node_in_the_lan(self):
        items = {"c": project("card", transports=transports("lan_tcp"))}
        mdl = diagram.model(items, facts(), "featured")
        nodes = {n["id"]: n for n in mdl["nodes"]}
        edge = mdl["edges"][0]
        self.assertEqual(nodes[edge["src"]]["key"], "browser")
        self.assertEqual(nodes[edge["src"]]["zone"], "lan")

    def test_featured_scope_leaves_out_table_projects_and_all_scope_keeps_them(self):
        items = {
            "a": project(transports=transports("serial")),
            "b": project(tier="table", repo="ha_int_y", transports=transports("ble")),
        }
        self.assertEqual([e["kind"] for e in diagram.model(items, facts(), "featured")["edges"]],
                         ["serial"])  # fmt: skip
        self.assertEqual([e["kind"] for e in diagram.model(items, facts(), "all")["edges"]],
                         ["serial", "ble"])  # fmt: skip

    def test_hacs_edge_only_when_hacs_json_is_true_for_an_integration_or_card(self):
        for kind in ("integration", "card"):
            items = {"a": project(kind)}
            on = diagram.model(items, facts(hacs=True), "featured")
            self.assertEqual([e["kind"] for e in on["edges"]], ["hacs"], kind)
            self.assertEqual(on["edges"][0]["label"], "HACS: code, unsigned")
        items = {"a": project()}
        for value in (False, None):
            off = diagram.model(items, facts(hacs=value), "featured")
            self.assertEqual(off["edges"], [])
        app = diagram.model({"a": project("app")}, facts(hacs=True), "featured")
        self.assertEqual(app["edges"], [])

    def test_hacs_edge_goes_from_github_into_core(self):
        mdl = diagram.model({"a": project()}, facts(hacs=True), "featured")
        nodes = {n["id"]: n for n in mdl["nodes"]}
        edge = mdl["edges"][0]
        self.assertEqual(nodes[edge["src"]]["label"], "GitHub")
        self.assertEqual(nodes[edge["dst"]]["key"], "core")

    def test_attested_edge_only_when_an_app_release_is_attested(self):
        on = diagram.model({"a": project("app")}, facts(attested=True), "featured")
        self.assertEqual([e["kind"] for e in on["edges"]], ["attested"])
        self.assertEqual(on["edges"][0]["label"], "App image: attested")
        nodes = {n["id"]: n for n in on["nodes"]}
        self.assertEqual(nodes[on["edges"][0]["dst"]]["key"], "app")
        for value in (False, None, "true"):
            off = diagram.model({"a": project("app")}, facts(attested=value), "featured")
            self.assertEqual(off["edges"], [])
        integration = diagram.model({"a": project()}, facts(attested=True), "featured")
        self.assertEqual(integration["edges"], [])

    def test_empty_scope_still_has_core_and_four_zones(self):
        mdl = diagram.model({}, {}, "featured")
        self.assertEqual([z["id"] for z in mdl["zones"]], ["devices", "host", "lan", "cloud"])
        self.assertEqual([n["key"] for n in mdl["nodes"]], ["core"])
        for variant in ("wide", "narrow"):
            self.assertIn("<svg", diagram.render_svg(mdl, variant))


class SvgTest(unittest.TestCase):
    def test_wide_and_narrow_viewboxes(self):
        mdl = full_model()
        wide = diagram.render_svg(mdl, "wide")
        self.assertIn(f'viewBox="0 0 600 {diagram.wide_height(mdl)}"', wide)
        narrow = diagram.render_svg(mdl, "narrow")
        self.assertRegex(narrow, r'viewBox="0 0 360 \d+"')
        self.assertEqual(re.search(r'viewBox="0 0 (\d+) (\d+)"', narrow).group(1), "360")

    def test_accessible_name_and_role(self):
        for variant in ("wide", "narrow"):
            svg = diagram.render_svg(full_model(), variant)
            self.assertIn('role="img"', svg)
            self.assertIn(f'aria-labelledby="{variant}-title"', svg)
            self.assertIn(f'<title id="{variant}-title">', svg)

    def test_wide_has_red_dashed_boundary_with_label(self):
        svg = diagram.render_svg(full_model(), "wide")
        self.assertIn('class="dg-boundary"', svg)
        self.assertIn("Trust boundary</text>", svg)

    def test_no_ids_repeat_across_both_variants(self):
        mdl = diagram.model(
            {"a": project(transports=transports(*KINDS)), "b": project("app", order=2)},
            facts(attested=True), "featured",
        )  # fmt: skip
        found = ids_of(diagram.diagram_html(mdl))
        self.assertEqual(len(found), len(set(found)))
        wide = ids_of(diagram.render_svg(mdl, "wide"))
        narrow = ids_of(diagram.render_svg(mdl, "narrow"))
        self.assertTrue(all(i.startswith("wide") for i in wide))
        self.assertTrue(all(i.startswith("narrow") for i in narrow))

    def test_no_style_attribute_script_or_event_handler(self):
        html_text = diagram.diagram_html(full_model())
        page = htmlrules.parse_page(html_text)
        self.assertEqual(htmlrules.check_no_script("x.html", page), [])
        self.assertNotIn("style=", html_text)
        self.assertNotIn("<script", html_text)

    def test_labels_are_escaped(self):
        items = {"a": project(transports=[{"kind": "lan_tcp", "to": '<b>&"x"</b>'}])}
        html_text = diagram.diagram_html(diagram.model(items, facts(), "featured"))
        self.assertNotIn("<b>", html_text)
        self.assertIn("&lt;b&gt;", html_text)

    def test_long_labels_are_wrapped_to_fit_the_zone(self):
        long = "A very long vendor cloud service name that cannot fit"
        items = {"a": project(transports=[{"kind": "cloud_https", "to": long}])}
        mdl = diagram.model(items, facts(), "featured")
        for variant, width in (("wide", diagram.WIDE_LINE), ("narrow", diagram.NARROW_LINE)):
            svg = diagram.render_svg(mdl, variant)
            labels = re.findall(r'class="dg-label"[^>]*>([^<]*)<', svg)
            self.assertTrue(all(len(text) <= width for text in labels), labels)
        self.assertEqual(diagram.wrap("one two three", 7), ["one two", "three"])
        self.assertTrue(diagram.wrap("x" * 40, 10, 1)[0].endswith("..."))

    def test_unknown_variant_is_rejected(self):
        with self.assertRaises(ValueError):
            diagram.render_svg(full_model(), "huge")

    def test_many_parallel_edges_stay_inside_their_nodes(self):
        items = {"a": project(transports=[{"kind": "lan_tcp", "to": "Dev"}] * 6)}
        for variant in ("wide", "narrow"):
            svg = diagram.render_svg(diagram.model(items, facts(), "featured"), variant)
            self.assertEqual(svg.count('class="edge edge-lan_tcp"'), 6)
            boxes = [
                tuple(float(v) for v in m)
                for m in re.findall(
                    r'class="dg-box" x="([\d.-]+)" y="([\d.-]+)" '
                    r'width="([\d.-]+)" height="([\d.-]+)"',
                    svg,
                )
            ]
            num = r"([\d.-]+)"
            ends = re.findall(rf'class="edge-line" d="M{num} {num}L{num} {num}"', svg)
            self.assertEqual(len(ends), 6)
            for x1, y1, x2, y2 in ends:
                for x, y in ((float(x1), float(y1)), (float(x2), float(y2))):
                    on_a_box = any(
                        bx - 0.1 <= x <= bx + bw + 0.1 and by - 0.1 <= y <= by + bh + 0.1
                        for bx, by, bw, bh in boxes
                    )
                    where = f"{variant} edge end ({x}, {y})"
                    self.assertTrue(on_a_box, f"{where} is outside every node")


class TextTableTest(unittest.TestCase):
    def test_table_lists_every_edge(self):
        mdl = diagram.model(
            {"a": project(transports=transports(*KINDS) + [{"kind": "lan_tcp", "to": "Two"}])},
            facts(hacs=True), "featured",
        )  # fmt: skip
        table = diagram.text_table(mdl)
        self.assertTrue(table.startswith("<details"))
        body = table.split("<tbody>")[1]
        self.assertEqual(body.count("<tr>"), len(mdl["edges"]))
        for edge in mdl["edges"]:
            self.assertIn(diagram.esc(edge["label"]), body)
        self.assertIn("HACS: code, unsigned", body)

    def test_aux_edge_is_noted_and_empty_model_says_so(self):
        items = {"a": project(transports=[{"kind": "cloud_https", "to": "NVD", "aux": True}])}
        table = diagram.text_table(diagram.model(items, facts(), "featured"))
        self.assertIn("Not implied by the manifest", table)
        self.assertIn("No connections", diagram.text_table(diagram.model({}, {}, "featured")))


def node_boxes(svg: str) -> list[tuple[str, float, float, float, float, list[tuple[float, str]]]]:
    """(zone, x, y, w, h, [(text y, text)]) for every node group in an SVG."""
    found = []
    for zone, body in re.findall(r'<g id="[^"]*" class="dg-node dg-zone-(\w+)">(.*?)</g>', svg):
        rect = re.search(r'x="([\d.-]+)" y="([\d.-]+)" width="([\d.-]+)" height="([\d.-]+)"', body)
        pairs = re.findall(r'<text[^>]* y="([\d.-]+)"[^>]*>([^<]*)<', body)
        texts = [(float(y), t) for y, t in pairs]
        x, y, w, h = (float(v) for v in rect.groups())
        found.append((zone, x, y, w, h, texts))
    return found


def real_models() -> list[dict]:
    ctx, problems = build.make_context(REPO)
    assert ctx is not None, problems
    return [diagram.model(ctx.projects, ctx.facts, scope) for scope in ("featured", "all")]


def crowded_model() -> dict:
    far = [{"kind": k, "to": f"{k} device number {i}"} for k in ("lan_tcp", "cloud_https")
           for i in range(9)]  # fmt: skip
    return diagram.model({"a": project(transports=far)}, facts(), "featured")


class FitTest(unittest.TestCase):
    def check_fit(self, mdl: dict, label: str) -> None:
        for variant, width in (("wide", diagram.WIDE_LINE), ("narrow", diagram.NARROW_LINE)):
            svg = diagram.render_svg(mdl, variant)
            vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
            vw, vh = int(vb.group(1)), int(vb.group(2))
            boxes = node_boxes(svg)
            self.assertEqual(len(boxes), len(mdl["nodes"]), f"{label} {variant}")
            for _zone, x, y, w, h, texts in boxes:
                self.assertGreaterEqual(x, 0, f"{label} {variant}")
                self.assertGreaterEqual(y, 0, f"{label} {variant}")
                self.assertLessEqual(x + w, vw, f"{label} {variant}")
                self.assertLessEqual(y + h, vh, f"{label} {variant}")
                self.assertTrue(texts, f"{label} {variant}")
                for text_y, text in texts:
                    self.assertLessEqual(len(text), width)
                    self.assertTrue(y < text_y < y + h, f"{label} {variant} {text}")
            for i, (za, xa, ya, wa, ha, _) in enumerate(boxes):
                for zb, xb, yb, wb, hb, _ in boxes[i + 1 :]:
                    apart = xa + wa <= xb or xb + wb <= xa or ya + ha <= yb or yb + hb <= ya
                    self.assertTrue(apart, f"{label} {variant}: {za} and {zb} boxes overlap")

    def test_boxes_fit_and_never_overlap_on_the_real_content(self):
        for scope, mdl in zip(("featured", "all"), real_models(), strict=True):
            self.check_fit(mdl, scope)

    def test_boxes_fit_when_a_zone_holds_more_nodes_than_the_old_height(self):
        mdl = crowded_model()
        zones = {z["id"]: len(z["nodes"]) for z in mdl["zones"]}
        self.assertGreater(max(zones.values()), 8)
        self.check_fit(mdl, "crowded")
        self.assertGreater(diagram.wide_height(mdl), 440)

    def test_wide_height_follows_the_tallest_zone(self):
        small = diagram.wide_height(full_model())
        self.assertLess(small, diagram.wide_height(crowded_model()))
        again = diagram.render_svg(crowded_model(), "wide")
        self.assertEqual(again, diagram.render_svg(crowded_model(), "wide"))

    def test_real_content_keeps_one_group_per_transport(self):
        for mdl in real_models():
            drawn = len(diagram.drawn_edges(mdl))
            for variant in ("wide", "narrow"):
                svg = diagram.render_svg(mdl, variant)
                self.assertEqual(len(re.findall(r'<g id="\w+-edge-', svg)), drawn)
            self.assertEqual(diagram.edge_table(mdl, "x").count("<tr>"), len(mdl["edges"]) + 1)

    def test_internal_edges_have_their_own_dash_pattern(self):
        css = (REPO / "static" / "site.css").read_text(encoding="utf-8")

        def dash(kind: str) -> str:
            rules = re.findall(rf"\.edge-{kind} \.edge-line \{{([^}}]*)\}}", css)
            found = [d for r in rules for d in re.findall(r"stroke-dasharray:\s*([^;]+);", r)]
            return found[-1].strip() if found else "none"

        self.assertNotEqual(dash("internal"), "none")
        self.assertNotEqual(dash("internal"), dash("lan_tcp"))
        self.assertNotEqual(dash("internal"), dash("ble"))
        key = diagram.line_key(full_model())
        self.assertIn("edge-internal", key)
        self.assertIn("edge-lan_tcp", key)


class FigureTest(unittest.TestCase):
    def self_edge_model(self) -> dict:
        mdl = full_model()
        core = next(n["id"] for n in mdl["nodes"] if n["label"] == "Home Assistant Core")
        mdl["edges"].append(
            {"id": "e99", "kind": "internal", "src": core, "dst": core, "label": "Loop",
             "projects": ["a"], "aux": False}
        )  # fmt: skip
        return mdl

    def test_self_edges_are_in_the_table_but_not_drawn(self):
        mdl = self.self_edge_model()
        drawn = len(mdl["edges"]) - 1
        for variant in ("wide", "narrow"):
            svg = diagram.render_svg(mdl, variant)
            self.assertEqual(len(re.findall(r'<g id="[a-z]+-edge-', svg)), drawn, variant)
            self.assertNotIn("-edge-e99", svg)
        body = diagram.text_table(mdl).split("<tbody>")[1]
        self.assertEqual(body.count("<tr>"), len(mdl["edges"]))
        self.assertIn("Loop", body)

    def test_figure_wraps_both_svgs_key_and_table(self):
        text = diagram.diagram_html(full_model())
        self.assertTrue(text.startswith('<figure class="diagram-figure">'))
        self.assertTrue(text.endswith("</figure>"))
        self.assertIn("<figcaption>The text version lists every connection.</figcaption>", text)
        for needle in ("diagram-wide", "diagram-narrow", "dg-key", "diagram-table"):
            self.assertIn(needle, text)

    def test_key_lists_exactly_the_kinds_present(self):
        items = {"a": project(transports=transports("serial", "lan_tcp"))}
        mdl = diagram.model(items, facts(hacs=True), "featured")
        key = diagram.line_key(mdl)
        words = re.findall(r"<span>([^<]*)</span>", key)
        self.assertEqual(words, ["Serial", "LAN TCP", "Code delivery, unsigned"])
        self.assertEqual(key.count("aria-hidden"), 3)
        self.assertEqual(len(re.findall(r'class="edge edge-', key)), 3)
        self.assertEqual(diagram.line_key(diagram.model({}, {}, "featured")), "")
        all_words = re.findall(r"<span>([^<]*)</span>", diagram.line_key(full_model()))
        self.assertEqual(len(all_words), len(KINDS))

    def test_table_is_stacked_and_every_cell_has_a_data_label(self):
        table = diagram.text_table(full_model())
        self.assertIn('<table class="stack">', table)
        body = table.split("<tbody>")[1]
        cells = len(re.findall(r"<t[hd][ >]", body))
        self.assertEqual(cells, len(re.findall(r"<t[hd] [^>]*data-label=", body)))
        self.assertIn('<th scope="row" data-label="From">', body)


class PageTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        shutil.copytree(FIXTURE, self.root)
        shutil.copytree(REPO / "static", self.root / "static")
        shutil.copytree(REPO / "templates", self.root / "templates")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(build.main(["--root", str(self.root)]), 0)
        self.dist = self.root / "dist"

    def test_index_and_security_embed_both_variants_and_the_table(self):
        for name in ("index.html", "security.html"):
            text = (self.dist / name).read_text(encoding="utf-8")
            self.assertIn('class="diagram diagram-wide"', text, name)
            self.assertIn('class="diagram diagram-narrow"', text, name)
            self.assertIn('class="diagram-table"', text, name)
            self.assertEqual(text.count("edge edge-serial"), 3, name)  # wide, narrow, key

    def test_print_only_copy_of_the_table_is_on_index_and_security(self):
        for name in ("index.html", "security.html"):
            text = (self.dist / name).read_text(encoding="utf-8")
            wrapper = re.search(r'<div class="print-only">(.*?)</div>', text, re.S)
            self.assertIsNotNone(wrapper, name)
            copy = wrapper.group(1)
            self.assertIn("<table", copy, name)
            self.assertNotIn("<details", copy, name)
            self.assertNotIn(" id=", copy, name)
            shown = re.search(r'<details class="diagram-table">.*?</details>', text, re.S)
            self.assertEqual(copy.count("<tr>"), shown.group(0).count("<tr>"), name)

    def test_no_two_elements_on_a_page_share_an_id(self):
        for path in self.dist.rglob("*.html"):
            found = ids_of(path.read_text(encoding="utf-8"))
            self.assertEqual(len(found), len(set(found)), path.name)

    def test_stylesheet_styles_every_edge_kind_and_switches_variants(self):
        css = (REPO / "static" / "site.css").read_text(encoding="utf-8")
        for kind in (*KINDS, "hacs", "attested"):
            self.assertIn(f".edge-{kind}", css)
        self.assertIn(".diagram-narrow", css)
        self.assertIn(".dg-boundary", css)


class ReachSummaryTest(unittest.TestCase):
    def reach(self, *kinds: str) -> str:
        return diagram.reach_summary(project(transports=[{"kind": k, "to": "x"} for k in kinds]))

    def test_zones_follow_diagram_order_not_declaration_order(self):
        self.assertEqual(
            self.reach("cloud_https", "lan_tcp", "serial"),
            "devices (serial), LAN (TCP), vendor cloud (HTTPS)",
        )

    def test_kinds_in_one_zone_are_grouped_and_deduplicated(self):
        self.assertEqual(self.reach("ble", "serial", "serial"), "devices (serial, Bluetooth LE)")
        self.assertEqual(self.reach("lan_udp", "lan_tcp"), "LAN (TCP, UDP)")

    def test_internal_only_and_no_transports_are_empty(self):
        self.assertEqual(self.reach("internal"), "")
        self.assertEqual(self.reach(), "")
        self.assertEqual(diagram.reach_summary(project()), "")

    def test_aux_transports_are_not_in_the_main_summary(self):
        transports = [
            {"kind": "serial", "to": "x"},
            {"kind": "lan_tcp", "to": "x", "aux": True},
            {"kind": "cloud_https", "to": "x", "aux": True},
        ]
        proj = project(transports=transports)
        self.assertEqual(diagram.reach_summary(proj), "devices (serial)")
        self.assertEqual(diagram.reach_aux_summary(proj), "LAN (TCP), vendor cloud (HTTPS)")
        self.assertEqual(
            diagram.reach_line(proj),
            "Reaches: devices (serial); optional or auxiliary: LAN (TCP), vendor cloud (HTTPS)",
        )

    def test_only_aux_transports_give_only_the_secondary_part(self):
        proj = project(transports=[{"kind": "cloud_https", "to": "x", "aux": True}])
        self.assertEqual(diagram.reach_summary(proj), "")
        want = "Reaches, optional or auxiliary: vendor cloud (HTTPS)"
        self.assertEqual(diagram.reach_line(proj), want)

    def test_main_only_line_has_no_secondary_part(self):
        proj = project(transports=[{"kind": "lan_tcp", "to": "x"}])
        self.assertEqual(diagram.reach_line(proj), "Reaches: LAN (TCP)")
        self.assertEqual(diagram.reach_line(project()), "")

    def test_reach_false_opts_a_transport_out(self):
        transports = [
            {"kind": "serial", "to": "x"},
            {"kind": "lan_tcp", "to": "x", "aux": True, "reach": False},
            {"kind": "cloud_https", "to": "x", "reach": True},
        ]
        got = diagram.reach_summary(project(transports=transports))
        self.assertEqual(got, "devices (serial), vendor cloud (HTTPS)")
        self.assertEqual(diagram.reach_aux_summary(project(transports=transports)), "")
        transports[0]["reach"] = False
        transports[2]["reach"] = False
        self.assertEqual(diagram.reach_line(project(transports=transports)), "")


class RealReachesTest(unittest.TestCase):
    def test_main_part_lists_only_zones_of_non_aux_transports(self):
        projects = content.load_content(REPO)[0]["projects"]
        featured = [p for p in projects.values() if p.get("tier") == "featured"]
        self.assertTrue(featured)
        for proj in featured:
            main_zones = {
                diagram.REACH_ZONES[diagram.KIND_ZONE[str(t["kind"])]]
                for t in proj.get("transports", [])
                if t.get("aux") is not True
                and t.get("reach") is not False
                and t["kind"] in diagram.REACH_WORDS
            }
            listed = re.findall(r"(?:^|, )([^,(]+) \(", diagram.reach_summary(proj))
            self.assertEqual(set(listed), main_zones, proj["title"])
            line = diagram.reach_line(proj)
            if main_zones:
                self.assertTrue(line.startswith("Reaches: "), line)
            elif line:
                self.assertTrue(line.startswith("Reaches, optional or auxiliary: "), line)


if __name__ == "__main__":
    unittest.main()

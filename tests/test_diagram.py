"""Hero diagram tests: model, panel, text table and the pages that embed it."""

import contextlib
import io
import re
import shutil
import tempfile
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import build
from sitelib import content, diagram, htmlrules

REPO = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "site_basic"
OUTSIDE = diagram.OUTSIDE_KINDS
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
        panel = diagram.panel_html(mdl, {}, "featured")
        self.assertIn("Home Assistant host", panel)
        self.assertNotIn("pd-zone", panel)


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


def real_context():
    ctx, problems = build.make_context(REPO)
    assert ctx is not None, problems
    return ctx


_REAL_DIST: list[Path] = []


def real_dist() -> Path:
    """The real site built once into a temporary folder, so link checks use real files."""
    if not _REAL_DIST:
        tmp = tempfile.TemporaryDirectory()
        unittest.addModuleCleanup(tmp.cleanup)
        out = Path(tmp.name) / "dist"
        with contextlib.redirect_stdout(io.StringIO()):
            assert build.main(["--root", str(REPO), "--out", str(out)]) == 0
        _REAL_DIST.append(out)
    return _REAL_DIST[0]


def markup_inside_aux(mdl: dict) -> int:
    return sum(
        len(e["projects"]) for e in mdl["edges"]
        if e["aux"] and e["kind"] == "internal" and e["src"] != e["dst"]
    )  # fmt: skip


class Panel(HTMLParser):
    """Collects the panel's structure: sections, far ends, users, combos and lists."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, str]] = []
        self.users: list[dict] = []  # section kind, far end, name, href, optional
        self.inside: list[dict] = []
        self.delivery: list[str] = []
        self.combos: list[dict] = []
        self.counts: dict[str, str] = {}
        self.links: list[str] = []
        self.headings: list[tuple[str, str]] = []
        self.spoken: list[str] = []
        self._text: list[str] = []
        self._cur: dict | None = None
        self._far = ""

    def classes(self, tag: str) -> list[str]:
        return [c for t, c in self.stack if t == tag]

    def in_class(self, name: str) -> bool:
        return any(name in c.split() for _, c in self.stack)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ("@hidden" if a.get("aria-hidden") == "true" else "")
        self.stack.append((tag, cls))
        if tag == "div" and "pd-combo" in cls.split():
            self.combos.append({"title": "", "count": "", "names": []})
        if tag == "a":
            self.links.append(a.get("href") or "")
            if self._cur is not None:
                self._cur["href"] = a.get("href")
        if tag == "li" and self.in_class("pd-users"):
            self._cur = {"name": "", "href": None, "optional": False}
        if tag == "li" and self.in_class("pd-names"):
            self._cur = {"name": "", "href": None, "tag": ""}
        if tag == "li" and self.in_class("pd-delivery"):
            self._cur = {"text": ""}
        self._text = []

    def handle_data(self, data):
        if self.in_class("visually-hidden"):
            self.spoken.append(data)
            return
        self._text.append(data)
        if self._cur is not None:
            top_cls = self.stack[-1][1] if self.stack else ""
            if "pd-opt" in top_cls.split():
                self._cur["optional"] = True
            elif "pd-tag" in top_cls.split():
                self._cur["tag"] = data
            elif "name" in self._cur:
                self._cur["name"] += data
            else:
                self._cur["text"] += data

    def handle_endtag(self, tag):
        text = "".join(self._text)
        _, cls = self.stack[-1]
        names = cls.split()
        if tag == "span" and "pd-far" in names:
            self._far = text
        visual = tag == "span" and "@hidden" in names and self.in_class("pd-count")
        if visual and self.combos and self.in_class("pd-combo"):
            self.combos[-1]["count"] = text
        if tag == "span" and "pd-title" in names and self.in_class("pd-combo"):
            self.combos[-1]["title"] = text
        if visual and self.in_class("pd-conn"):
            kind = [c for c in self.classes("div") if "pd-conn-" in c][-1].split("pd-conn-")[1]
            self.counts[kind] = text
        if tag == "li" and self._cur is not None:
            cur, self._cur = self._cur, None
            cur["name"] = cur.get("name", "").strip()
            if self.in_class("pd-delivery"):
                self.delivery.append(cur["text"])
            elif self.in_class("pd-names"):
                self.combos[-1]["names"].append(cur)
            elif self.in_class("pd-inside"):
                self.inside.append({**cur, "far": self._far})
            else:
                section = [c for c in self.classes("div") if "pd-conn-" in c][-1]
                kind = section.split("pd-conn-")[1].split()[0]
                self.users.append({**cur, "kind": kind, "far": self._far})
        self.stack.pop()
        self._text = []


def parse_panel(markup: str) -> Panel:
    parser = Panel()
    parser.feed(markup)
    return parser


def expected_transports(projects: dict, scope: str, mdl: dict) -> Counter:
    """(kind, far end, title, aux) for every non-self, non-delivery transport edge."""
    nodes = {n["id"]: n for n in mdl["nodes"]}
    found: Counter = Counter()
    for edge in mdl["edges"]:
        if edge["kind"] in diagram.DELIVERY_KINDS or edge["src"] == edge["dst"]:
            continue
        for slug in edge["projects"]:
            title = projects[slug]["title"]
            found[(edge["kind"], nodes[edge["dst"]]["label"], title, edge["aux"])] += 1
    return found


class AccessibleTextTest(unittest.TestCase):
    def setUp(self):
        ctx = real_context()
        self.projects = ctx.projects
        self.mdl = diagram.model(ctx.projects, ctx.facts, "all")
        self.markup = diagram.panel_html(self.mdl, self.projects, "all")

    def test_diagram_emits_no_region_landmarks(self):
        self.assertNotIn("<section", self.markup)
        self.assertNotIn("aria-labelledby", self.markup)
        self.assertNotIn("<section", diagram.diagram_html(self.mdl, self.projects, "all"))

    def test_combo_titles_are_not_headings(self):
        self.assertIn('<p class="pd-h-combo">', self.markup)
        for combo in re.findall(r'<div class="pd-combo">(.*?)</p>', self.markup, re.S):
            self.assertNotRegex(combo, r"<h[1-6]")
        self.assertNotRegex(self.markup, r'<h[1-6][^>]*class="pd-h-combo"')

    def test_count_chips_have_spoken_text_and_aria_hidden_visuals(self):
        chips = re.findall(r'<span class="pd-count">(.*?)</span></span>', self.markup)
        self.assertTrue(chips)
        for chip in chips:
            self.assertRegex(
                chip,
                r'^<span aria-hidden="true">[^<]+</span>'
                r'<span class="visually-hidden">, \d+ (connection|project)s?$',
            )
        conn = re.search(r'pd-h-conn.*?<span class="pd-count">(.*?)</span></span>', self.markup)
        self.assertIn("×", conn.group(1).split("</span>")[0])
        self.assertNotIn("×", conn.group(1).split("</span>")[1])

    def test_chip_wording_is_singular_for_one(self):
        self.assertEqual(
            diagram.count_chip("1", diagram.counted(1, "project")),
            '<span class="pd-count"><span aria-hidden="true">1</span>'
            '<span class="visually-hidden">, 1 project</span></span>',
        )
        self.assertEqual(diagram.counted(2, "connection"), "2 connections")

    def test_optional_and_tag_chips_have_a_spoken_separator(self):
        self.assertRegex(self.markup, r'visually-hidden">, </span> <span class="pd-opt">optional')
        self.assertRegex(self.markup, r'visually-hidden">, </span> <span class="pd-tag">')


class PanelStructureTest(unittest.TestCase):
    def check_scope(self, projects: dict, facts_: dict, scope: str, pages: set[str]) -> None:
        mdl = diagram.model(projects, facts_, scope)
        markup = diagram.panel_html(mdl, projects, scope)
        panel = parse_panel(markup)
        label = scope
        want = expected_transports(projects, scope, mdl)
        outside = Counter({k: n for k, n in want.items() if k[0] != "internal"})
        got = Counter((u["kind"], u["far"], u["name"], u["optional"]) for u in panel.users)
        self.assertEqual(got, outside, label)
        got_inside = Counter(("internal", u["far"], u["name"], u["optional"]) for u in panel.inside)
        self.assertEqual(got_inside, Counter(k for k in want.elements() if k[0] == "internal"),
                         label)  # fmt: skip
        delivery = [e for e in mdl["edges"] if e["kind"] in diagram.DELIVERY_KINDS]
        self.assertEqual(len(panel.delivery), len(delivery), label)
        for edge, text in zip(delivery, panel.delivery, strict=True):
            self.assertTrue(text.startswith(edge["label"] + ", into "), text)
        for kind, count in panel.counts.items():
            n = sum(1 for u in panel.users if u["kind"] == kind)
            self.assertEqual(count, f"{n} × {diagram.COUNT_WORDS[kind]}", f"{label} {kind}")
        self.assertEqual(set(panel.counts), {u["kind"] for u in panel.users}, label)
        inside_n = len(panel.inside)
        if inside_n:
            self.assertIn(f"Inside the host ({inside_n} connections)", markup, label)
        else:
            self.assertNotIn("pd-inside", markup, label)
        self.check_combos(projects, scope, panel, label)
        for href in panel.links:
            self.assertIn(href, pages, label)
        self.assertEqual(markup.count('class="pd-boundary"'), 1, label)
        self.assertNotIn("<svg", markup)
        self.assertNotIn("style=", markup)

    def check_combos(self, projects: dict, scope: str, panel: Panel, label: str) -> None:
        in_scope = diagram.in_scope(projects, scope)
        seen: Counter = Counter()
        for combo in panel.combos:
            self.assertEqual(combo["count"], str(len(combo["names"])), label)
            titles = [n["name"] for n in combo["names"]]
            self.assertEqual(titles, sorted(titles, key=str.casefold), label)
            for entry in combo["names"]:
                match = [
                    p for _, p in in_scope
                    if p["title"] == entry["name"] and diagram.combo_kinds(p) == self.kinds(combo)
                ]  # fmt: skip
                self.assertTrue(match, f"{label}: {entry['name']} under {combo['title']}")
                seen[entry["name"]] += 1
        self.assertEqual(seen, Counter(p["title"] for _, p in in_scope), label)
        order = [
            (not self.kinds(c), -len(self.kinds(c)), [OUTSIDE.index(k) for k in self.kinds(c)])
            for c in panel.combos
        ]  # fmt: skip
        self.assertEqual(order, sorted(order), label)
        if panel.combos and not self.kinds(panel.combos[-1]):
            self.assertEqual(panel.combos[-1]["title"], "No outside connection declared")

    @staticmethod
    def kinds(combo: dict) -> tuple[str, ...]:
        if combo["title"] == diagram.NO_COMBO_TITLE:
            return ()
        words = {w: k for k, w in diagram.KIND_WORDS.items()}
        return tuple(words[w] for w in combo["title"].split(" + "))

    def test_real_content_both_scopes(self):
        ctx = real_context()
        pages = {"/" + p.relative_to(real_dist()).as_posix() for p in real_dist().rglob("*.html")}
        for scope in ("featured", "all"):
            self.check_scope(ctx.projects, ctx.facts, scope, pages)

    def test_titles_are_unique_so_matching_by_title_is_sound(self):
        ctx = real_context()
        items, _ = self.fixture_projects()
        for projects in (ctx.projects, items):
            titles = [p["title"] for p in projects.values()]
            self.assertEqual(len(titles), len(set(titles)))

    def test_far_ends_are_ordered_by_transport_count_then_name(self):
        ctx = real_context()
        for scope in ("featured", "all"):
            mdl = diagram.model(ctx.projects, ctx.facts, scope)
            panel = parse_panel(diagram.panel_html(mdl, ctx.projects, scope))
            for kind in diagram.OUTSIDE_KINDS:
                ends: list[str] = []
                size: Counter = Counter()
                for u in panel.users:
                    if u["kind"] == kind:
                        if u["far"] not in ends:
                            ends.append(u["far"])
                        size[u["far"]] += 1
                keys = [(-size[e], e.casefold()) for e in ends]
                self.assertEqual(keys, sorted(keys), f"{scope} {kind}")

    def test_every_in_scope_project_is_in_exactly_one_combo(self):
        ctx = real_context()
        for scope in ("featured", "all"):
            mdl = diagram.model(ctx.projects, ctx.facts, scope)
            panel = parse_panel(diagram.panel_html(mdl, ctx.projects, scope))
            listed = sum(len(c["names"]) for c in panel.combos)
            self.assertEqual(listed, len(diagram.in_scope(ctx.projects, scope)), scope)
            titles = [n["name"] for c in panel.combos for n in c["names"]]
            self.assertEqual(len(titles), len(set(titles)), scope)

    def test_combos_with_the_same_number_of_kinds_follow_kind_order(self):
        items = {
            "a": project(title="A", transports=transports("cloud_https", "ble")),
            "b": project(title="B", transports=transports("lan_udp", "serial")),
            "c": project(title="C", transports=transports("lan_tcp", "serial")),
            "d": project(title="D", transports=transports("lan_tcp")),
            "e": project(title="E"),
        }
        panel = parse_panel(diagram.panel_html(diagram.model(items, {}, "all"), items, "all"))
        self.assertEqual(
            [c["title"] for c in panel.combos],
            [
                "Serial + LAN TCP",
                "Serial + LAN UDP",
                "Bluetooth LE + HTTPS to vendor cloud",
                "LAN TCP",
                "No outside connection declared",
            ],
        )

    def test_only_aux_transports_carry_the_optional_mark(self):
        ctx = real_context()
        mdl = diagram.model(ctx.projects, ctx.facts, "all")
        markup = diagram.panel_html(mdl, ctx.projects, "all")
        aux = sum(
            len(e["projects"]) for e in mdl["edges"]
            if e["aux"] and e["kind"] != "internal" and e["src"] != e["dst"]
        )  # fmt: skip
        self.assertEqual(markup.count('<span class="pd-opt">'), aux + markup_inside_aux(mdl))

    def fixture_projects(self) -> tuple[dict, dict]:
        items = {
            "a": project(title="Alpha", transports=[
                {"kind": "serial", "to": "Panel", "label": "RS-232 9600"},
                {"kind": "cloud_https", "to": "Vendor", "aux": True},
                {"kind": "lan_tcp", "to": "Box", "reach": False},
            ]),
            "b": project("app", order=2, repo="ha_app_y", title="beta app", transports=[
                {"kind": "internal", "to": "Home Assistant Core"},
                {"kind": "lan_tcp", "to": "box"},
                {"kind": "lan_udp", "to": "Box"},
            ]),
            "c": project("card", order=3, repo="ha_card_z", title="Gamma", transports=[
                {"kind": "lan_tcp", "to": "Box"},
            ]),
            "d": project(tier="table", repo="ha_int_d", title="Delta", transports=[
                {"kind": "ble", "to": "Lock"}, {"kind": "internal", "to": "Home Assistant Core"},
            ]),
            "e": project(tier="table", repo="ha_int_e", title="Epsilon"),
            "f": project(tier="table", repo="ha_int_f", title="<b>Phi</b>", transports=[
                {"kind": "cloud_https", "to": "Vendor"},
            ]),
        }  # fmt: skip
        return items, {
            "repos": {
                "ha_int_x": {"paths": {"hacs.json": True}, "release": {}},
                "ha_app_y": {"paths": {}, "release": {"attested": True}},
            }
        }

    def test_fixture_both_scopes(self):
        items, facts_ = self.fixture_projects()
        pages = {"/projects/a.html", "/projects/b.html", "/projects/c.html"}
        for scope in ("featured", "all"):
            self.check_scope(items, facts_, scope, pages)

    def test_fixture_details(self):
        items, facts_ = self.fixture_projects()
        mdl = diagram.model(items, facts_, "all")
        markup = diagram.panel_html(mdl, items, "all")
        panel = parse_panel(markup)
        # a transport with reach = false is listed in its section and counted in the combo
        self.assertIn(("lan_tcp", "Box", "Alpha", False), {
            (u["kind"], u["far"], u["name"], u["optional"]) for u in panel.users})  # fmt: skip
        combo_of = {n["name"]: c["title"] for c in panel.combos for n in c["names"]}
        self.assertEqual(combo_of["Alpha"], "Serial + LAN TCP + HTTPS to vendor cloud")
        self.assertEqual(combo_of["Epsilon"], "No outside connection declared")
        self.assertEqual(combo_of["beta app"], "LAN TCP + LAN UDP")
        self.assertIn('<span class="pd-tag">app</span>', markup)
        self.assertIn('<span class="pd-tag">card</span>', markup)
        self.assertIn("&lt;b&gt;Phi&lt;/b&gt;", markup)
        self.assertNotIn("<b>", markup)
        # far ends: most transports first, then name; same name in any case is one far end
        box = next(u for u in panel.users if u["kind"] == "lan_tcp")
        self.assertEqual(box["far"], "Box")
        self.assertEqual(sum(1 for u in panel.users if u["kind"] == "lan_tcp"), 3)
        self.assertEqual(panel.delivery, ["HACS: code, unsigned, into Home Assistant Core",
                                          "App image: attested, into App container"])  # fmt: skip
        # unlinked projects are plain text
        self.assertNotIn('href="/projects/d.html"', markup)

    def test_dom_order_and_omitted_zones(self):
        items, facts_ = self.fixture_projects()
        markup = diagram.panel_html(diagram.model(items, facts_, "all"), items, "all")
        marks = ["pd-devices", "pd-host", "pd-lan", "pd-boundary", "pd-cloud"]
        positions = [markup.index(f'class="{m}') if m == "pd-boundary" else markup.index(f"{m}\"")
                     for m in marks]  # fmt: skip
        self.assertEqual(positions, sorted(positions))
        only_lan = {"a": project(transports=transports("lan_tcp"))}
        small = diagram.panel_html(diagram.model(only_lan, {}, "featured"), only_lan, "featured")
        self.assertNotIn("pd-devices", small)
        self.assertNotIn("pd-cloud", small)
        self.assertNotIn("pd-conn-lan_udp", small)
        self.assertIn("pd-lan", small)

    def test_self_edges_only_in_the_text_table(self):
        mdl = FigureTest().self_edge_model()
        items = {"a": project(title="X", transports=transports(*KINDS))}
        markup = diagram.panel_html(mdl, items, "featured")
        panel = parse_panel(markup)
        self.assertEqual(len(panel.inside), 1)
        self.assertNotIn("Loop", markup)
        self.assertIn("Loop", diagram.text_table(mdl))


class FigureTest(unittest.TestCase):
    def self_edge_model(self) -> dict:
        mdl = full_model()
        core = next(n["id"] for n in mdl["nodes"] if n["label"] == "Home Assistant Core")
        mdl["edges"].append(
            {"id": "e99", "kind": "internal", "src": core, "dst": core, "label": "Loop",
             "projects": ["a"], "aux": False}
        )  # fmt: skip
        return mdl

    def test_figure_holds_the_panel_then_the_table_and_the_new_caption(self):
        items = {"a": project(transports=transports(*KINDS))}
        text = diagram.diagram_html(diagram.model(items, facts(), "featured"), items, "featured")
        self.assertTrue(text.startswith('<figure class="diagram-figure">'))
        self.assertTrue(text.endswith("</figure>"))
        caption = (
            "<figcaption>Each connection is listed once under its type; the text version "
            "gives every connection with its detail.</figcaption>"
        )
        self.assertIn(caption, text)
        self.assertLess(
            text.index('<div class="pd">'), text.index('<details class="diagram-table">')
        )
        for gone in ("<svg", "dg-key", "print-only", "diagram-wide", "diagram-narrow"):
            self.assertNotIn(gone, text)

    def test_table_is_stacked_and_every_cell_has_a_data_label(self):
        table = diagram.text_table(full_model())
        self.assertIn('<table class="stack">', table)
        body = table.split("<tbody>")[1]
        cells = len(re.findall(r"<t[hd][ >]", body))
        self.assertEqual(cells, len(re.findall(r"<t[hd] [^>]*data-label=", body)))
        self.assertIn('<th scope="row" data-label="From">', body)

    def test_no_style_attribute_script_or_event_handler(self):
        items = {"a": project(transports=transports(*KINDS))}
        text = diagram.diagram_html(diagram.model(items, facts(), "featured"), items, "featured")
        page = htmlrules.parse_page(text)
        self.assertEqual(htmlrules.check_no_script("x.html", page), [])
        self.assertNotIn("style=", text)
        self.assertNotIn("<script", text)

    def test_labels_are_escaped(self):
        items = {"a": project(transports=[{"kind": "lan_tcp", "to": '<b>&"x"</b>'}])}
        text = diagram.diagram_html(diagram.model(items, facts(), "featured"), items, "featured")
        self.assertNotIn("<b>", text)
        self.assertIn("&lt;b&gt;", text)

    def test_ids_are_unique_in_the_figure(self):
        items = {"a": project(transports=transports(*KINDS))}
        text = diagram.diagram_html(diagram.model(items, facts(), "featured"), items, "featured")
        found = ids_of(text)
        self.assertTrue(found)
        self.assertEqual(len(found), len(set(found)))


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

    def test_index_and_security_embed_the_panel_and_the_table(self):
        for name in ("index.html", "security.html"):
            text = (self.dist / name).read_text(encoding="utf-8")
            self.assertEqual(text.count('<div class="pd">'), 1, name)
            self.assertIn('class="diagram-table"', text, name)
            self.assertNotIn('<svg class="diagram', text, name)
            self.assertNotIn('class="print-only"', text, name)
            self.assertIn("pd-conn-serial", text, name)
            for href in re.findall(r'<a href="(/projects/[^"]+)"', text):
                self.assertTrue((self.dist / href.lstrip("/")).is_file(), href)

    def test_table_has_one_row_per_transport_and_matches_the_panel(self):
        for name in ("index.html", "security.html"):
            text = (self.dist / name).read_text(encoding="utf-8")
            shown = re.search(r'<details class="diagram-table">.*?</details>', text, re.S).group(0)
            panel = text[
                text.index('<div class="pd">') : text.index('<details class="diagram-table">')
            ]
            listed = len(re.findall(r'<ul class="pd-users">(.*?)</ul>', panel, re.S))
            users = sum(
                m.count("<li>") for m in re.findall(r'<ul class="pd-users">(.*?)</ul>', panel, re.S)
            )
            delivery = len(
                re.findall(r"<li><span class=\"pd-line pd-line-(?:hacs|attested)", panel)
            )
            rows = shown.count("<tr>") - 1
            self.assertEqual(rows, users + delivery, name)
            self.assertGreaterEqual(listed, 1, name)

    def test_diagram_h2_is_inside_the_hero_diagram_and_panel_zones_are_h3(self):
        text = (self.dist / "index.html").read_text(encoding="utf-8")
        hero = re.search(r'<div class="hero-diagram">(.*?)</figure>', text, re.S).group(1)
        self.assertEqual(len(re.findall(r"<h2[\s>]", hero)), 1)
        self.assertEqual(len(re.findall(r"<h1[\s>]", text)), 1)

    def test_headings_never_skip_a_level(self):
        for name in ("index.html", "security.html"):
            text = (self.dist / name).read_text(encoding="utf-8")
            levels = [int(n) for n in re.findall(r"<h([1-6])[\s>]", text)]
            self.assertEqual(levels[0], 1, name)
            for before, after in zip(levels, levels[1:], strict=False):
                self.assertLessEqual(after, before + 1, f"{name}: h{before} then h{after}")

    def test_index_panel_starts_at_h3_under_the_diagram_h2_and_security_at_h3(self):
        for name, top in (("index.html", 3), ("security.html", 3)):
            text = (self.dist / name).read_text(encoding="utf-8")
            self.assertIn(f'<h{top} id="pd-', text, name)
            self.assertRegex(text, rf'<h{top} id="[^"]+" class="pd-h-host">', name)

    def test_no_two_elements_on_a_page_share_an_id(self):
        for path in self.dist.rglob("*.html"):
            found = ids_of(path.read_text(encoding="utf-8"))
            self.assertEqual(len(found), len(set(found)), path.name)


class RealPagesTest(unittest.TestCase):
    def page(self, name: str) -> str:
        return (real_dist() / name).read_text(encoding="utf-8")

    def test_whole_real_pages_have_unique_ids(self):
        for name in ("index.html", "security.html"):
            found = ids_of(self.page(name))
            self.assertEqual(len(found), len(set(found)), name)

    def test_real_panel_links_point_to_built_pages(self):
        for name in ("index.html", "security.html"):
            text = self.page(name)
            start = text.index('<div class="pd">')
            panel = text[start : text.index('<details class="diagram-table">')]
            hrefs = re.findall(r'<a href="(/projects/[^"]+)"', panel)
            self.assertTrue(hrefs, name)
            for href in hrefs:
                self.assertTrue((real_dist() / href.lstrip("/")).is_file(), href)

    def test_real_pages_have_the_panel_and_no_svg_diagram(self):
        for name in ("index.html", "security.html"):
            text = self.page(name)
            self.assertEqual(text.count('<div class="pd">'), 1, name)
            self.assertNotIn('<svg class="diagram', text, name)

    def test_real_table_has_one_row_per_edge(self):
        ctx = real_context()
        for scope in ("featured", "all"):
            mdl = diagram.model(ctx.projects, ctx.facts, scope)
            text = diagram.diagram_html(mdl, ctx.projects, scope)
            self.assertEqual(diagram.edge_table(mdl, "x").count("<tr>"), len(mdl["edges"]) + 1)
            self.assertNotIn("<svg", text)
            found = ids_of(text)
            self.assertEqual(len(found), len(set(found)), scope)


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

"""Static stylesheet contract: tokens, theme blocks and contrast on both grounds."""

import re
import unittest
from pathlib import Path

from sitelib import assets

CSS = (Path(__file__).resolve().parent.parent / "static" / "site.css").read_text(encoding="utf-8")

LIGHT = {
    "bg": "#ffffff", "ink": "#141414", "muted": "#5c5c5c", "link": "#0a3d8f",
    "boundary": "#c8102e", "rule-strong": "#767676", "rule": "#dcdcdc", "surface": "#f4f4f4",
    "status-enforced": "#0b5a2a", "status-best_effort": "#00707f",
    "status-cosmetic": "#6a35b0", "status-advisory": "#7a5c00",
    "status-intent": "#3a3f4a", "status-unverified": "#9a0f66",
}
DARK = {
    "bg": "#111111", "ink": "#ededed", "muted": "#a8a8a8", "link": "#8db4ff",
    "boundary": "#ff5c66", "rule-strong": "#808080", "rule": "#2e2e2e", "surface": "#1b1b1b",
    "status-enforced": "#6fcf8a", "status-best_effort": "#4fc3d6",
    "status-cosmetic": "#bfa2f5", "status-advisory": "#e0bd55",
    "status-intent": "#c8ccd4", "status-unverified": "#ff8fc8",
}
TEXT = ("ink", "muted", "link", *[n for n in LIGHT if n.startswith("status-")])
GRAPHIC = ("boundary", "rule-strong")


def media_blocks(css: str) -> list[tuple[str, str]]:
    """Return (prelude, body) for each top-level @media block."""
    blocks = []
    for match in re.finditer(r"@media([^{]*)\{", css):
        end = assets._matching_brace(css, match.end() - 1)
        blocks.append((match.group(1).strip(), css[match.end() : end]))
    return blocks


PRINT = (Path(__file__).resolve().parent.parent / "static" / "print.css").read_text(
    encoding="utf-8"
)


class PrintCssTest(unittest.TestCase):
    def test_root_block_repeats_light_tokens_with_black_status(self):
        css = assets._COMMENT.sub("", PRINT)
        roots = re.findall(r":root\s*\{([^}]*)\}", css)
        self.assertEqual(len(roots), 1)
        found = assets._properties(css)
        light_css, _ = assets._split_dark(assets._COMMENT.sub("", CSS))
        site_light = assets._properties(light_css)
        expected = {
            name: "#000" if name.startswith("status-") else value
            for name, value in site_light.items()
            if name not in ("sans", "mono")
        }
        self.assertEqual(found, expected)

    def test_print_color_scheme_light(self):
        css = assets._COMMENT.sub("", PRINT)
        roots = re.findall(r":root\s*\{([^}]*)\}", css)
        self.assertEqual(len(roots), 1)
        self.assertRegex(roots[0], r"(?m)^\s*color-scheme:\s*light\s*;")

    def test_print_does_not_append_href_to_self_reported_mark(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(
            css, r"\.facts \.mark a::after\s*\{\s*content:\s*none\s*;?\s*\}"
        )

    def test_home_hide_rule_is_scoped_to_the_home_page(self):
        css = assets._COMMENT.sub("", PRINT)
        for match in re.finditer(r"([^{}]*)\{([^}]*display:\s*none[^}]*)\}", css):
            for selector in match.group(1).split(","):
                if re.search(r"#(claims|how|everything|contact)\b", selector):
                    self.assertTrue(selector.strip().startswith(".hero ~ "), selector)

    def test_print_hides_toc(self):
        css = assets._COMMENT.sub("", PRINT)
        hidden = re.findall(r"([^{}]*)\{[^}]*display:\s*none[^}]*\}", css)
        self.assertTrue(
            any(".toc" in [s.strip() for s in sel.split(",")] for sel in hidden), hidden
        )

    def test_kicker_is_mono_uppercase(self):
        css = assets._COMMENT.sub("", CSS)
        match = re.search(r"(?m)^\.kicker\s*\{([^}]*)\}", css)
        self.assertIsNotNone(match)
        body = match.group(1)
        self.assertRegex(body, r"font-family:\s*var\(--mono\)")
        self.assertRegex(body, r"font-size:\s*0\.75rem")
        self.assertRegex(body, r"text-transform:\s*uppercase")
        self.assertRegex(body, r"color:\s*var\(--muted\)")

    def test_print_hides_resume_line(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"(?m)^\.print-hide\s*\{\s*display:\s*none\s*;?\s*\}")

    def test_print_section_rules_keep_hero_about_work_only(self):
        css = assets._COMMENT.sub("", PRINT)
        hidden = set()
        for sel in re.findall(r"([^{}]+)\{[^}]*display:\s*none[^}]*\}", css):
            hidden.update(re.findall(r"\.hero ~ #([a-z]+)", sel))
        self.assertEqual(hidden, {"claims", "how", "contact"})
        self.assertFalse(hidden & {"about", "work"})

    def test_diagram_details_print_open(self):
        css = assets._COMMENT.sub("", PRINT)
        hidden = re.findall(r"([^{}]*)\{[^}]*display:\s*none[^}]*\}", css)
        for cls in ("diagram-table", "pd-inside"):
            opened = rf"\.{cls}::details-content[^{{}}]*\{{[^}}]*content-visibility:\s*visible"
            self.assertRegex(css, opened)
            self.assertFalse(any(f".{cls}" in sel for sel in hidden), cls)

    def test_panel_list_separators_never_lead_a_line(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertNotRegex(css, r"\.pd-(users|names) li \+ li::before")
        for cls in ("pd-users", "pd-names"):
            after = rf"\.{cls} li:not\(:last-child\)::after[^{{}}]*\{{[^}}]*content:\s*'\\00B7'"
            self.assertRegex(css, after)

    def test_panel_styles_use_classes_not_heading_tags(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertNotRegex(css, r"\.pd[\w-]*\s+h[1-6]\b")

    def test_print_hides_the_hero_diagram_that_holds_its_heading(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"\.hero-diagram[^{}]*\{[^}]*display:\s*none")

    def test_panel_tags_at_least_0_75rem(self):
        css = assets._COMMENT.sub("", CSS)
        rule = re.search(r"\.pd-opt,\s*\.pd-tag\s*\{([^}]*)\}", css)
        self.assertIsNotNone(rule)
        size = re.search(r"font-size:\s*([\d.]+)rem", rule.group(1))
        self.assertIsNotNone(size)
        self.assertGreaterEqual(float(size.group(1)), 0.75)

    def test_matrix_header_is_not_sticky_in_print(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"\.matrix thead th[^{}]*\{[^}]*position:\s*static")

    def test_print_keeps_legend_statuses_as_tags(self):
        # The legend terms are .status tags; print must not strip their border,
        # inline padding or weight the way it flattens dl.scope and dl.spec terms.
        css = assets._COMMENT.sub("", PRINT)
        for sel, body in re.findall(r"([^{}]*)\{([^}]*)\}", css):
            if "dl.legend dt" in sel:
                self.assertNotRegex(body, r"(?<![-\w])border:\s*0", sel)
                self.assertNotRegex(body, r"(?<![-\w])padding:", sel)
                self.assertNotRegex(body, r"font-weight", sel)

    def test_reaches_line_prints_at_body_size(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"\.row \.reaches[^{}]*\{[^}]*font-size:\s*9\.5pt")

    def test_page_rule_sets_margins_and_no_size(self):
        css = assets._COMMENT.sub("", PRINT)
        page = re.search(r"@page\s*\{([^}]*)\}", css)
        self.assertIsNotNone(page)
        self.assertIn("margin: 15mm 16mm 16mm", page.group(1))
        self.assertNotIn("size", page.group(1))


class SiteCssTest(unittest.TestCase):
    def setUp(self):
        stripped = assets._COMMENT.sub("", CSS)
        light_css, dark_css = assets._split_dark(stripped)
        self.dark_css = dark_css
        self.light = assets._properties(light_css)
        self.dark = assets._properties(dark_css or "")

    def rules(self, selector_pattern):
        css = assets._COMMENT.sub("", CSS)
        found = []
        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            selectors = [s.strip() for s in match.group(1).split(",")]
            if any(re.search(selector_pattern, s) for s in selectors):
                found.append((match.group(1).strip(), match.group(2)))
        return found

    def test_root_declares_color_scheme(self):
        css = assets._COMMENT.sub("", CSS)
        light, dark = assets._split_dark(css)
        self.assertRegex(light, r":root\s*\{[^}]*color-scheme:\s*light dark\s*;")
        self.assertNotIn("color-scheme", dark or "")

    def test_claim_list_edges_have_no_extra_strong_rules(self):
        for selector, body in self.rules(r"\.claims.*:(first|last)-child"):
            self.assertNotIn("rule-strong", body, selector)

    def test_claims_list_is_not_capped_at_68ch(self):
        # Project pages and the security register use the full width; only the
        # home page's top-claims list (a sibling of .hero) keeps the prose cap.
        rules = self.rules(r"ul\.claims")
        wide = [(s, b) for s, b in rules if ".hero" not in s]
        home = [(s, b) for s, b in rules if ".hero" in s]
        self.assertTrue(wide)
        for selector, body in wide:
            self.assertNotIn("68ch", body, selector)
            self.assertRegex(body, r"max-width:\s*none")
        self.assertEqual(len(home), 1)
        self.assertRegex(home[0][1], r"max-width:\s*68ch")

    def test_claim_notes_have_no_explicit_grid_row(self):
        for selector, body in self.rules(r"\.claim.*\.note"):
            self.assertNotIn("grid-row", body, selector)

    def test_one_dark_block_and_no_other_root_in_media(self):
        blocks = media_blocks(assets._COMMENT.sub("", CSS))
        dark = [b for b in blocks if re.search(r"prefers-color-scheme\s*:\s*dark", b[0])]
        self.assertEqual(len(dark), 1)
        self.assertEqual(len(re.findall(r":root", dark[0][1])), 1)
        for prelude, body in blocks:
            if (prelude, body) != dark[0]:
                self.assertNotIn(":root", body, prelude)

    def test_status_marks_are_border_shapes_without_backgrounds(self):
        css = assets._COMMENT.sub("", CSS)
        for key in ("enforced", "best_effort", "cosmetic", "advisory", "intent", "unverified"):
            self.assertRegex(css, rf"\.status-{key}::before\s*\{{", key)
        self.assertRegex(css, r"\.status::before\s*\{")
        for match in re.finditer(r"([^{}]*\.status[^{}]*)\{([^}]*)\}", css):
            self.assertNotIn("background", match.group(2), match.group(1))

    def _rule_bodies(self, selector):
        css = assets._COMMENT.sub("", CSS)
        return [b for s, b in re.findall(r"([^{}]*)\{([^}]*)\}", css) if s.strip() == selector]

    def test_status_is_bordered_tag_without_background(self):
        body = " ".join(self._rule_bodies(".status"))
        for decl in ("display: inline-flex", "text-transform: uppercase", "letter-spacing: 0.06em",
                     "font-size: 0.75rem", "line-height: 1.5", "padding: 0 0.45em",
                     "border: 1px solid currentColor"):
            self.assertIn(decl, body)
        self.assertNotIn("background", body)

    def test_status_mono_weight_is_400(self):
        body = " ".join(self._rule_bodies(".status"))
        self.assertIn("font-family: var(--mono)", body)
        self.assertIn("font-weight: 400", body)
        self.assertNotIn("font-weight: 600", body)

    def test_meta_num_uses_ink_token(self):
        body = " ".join(self._rule_bodies(".row .meta .num"))
        self.assertIn("color: var(--ink)", body)
        self.assertIn("font-weight: 600", body)

    def test_code_links_have_larger_underline_offset(self):
        for sel in ("a:has(> code)", "dl.evidence dd a"):
            bodies = self._rule_bodies(sel)
            self.assertEqual(len(bodies), 1, sel)
            self.assertIn("text-underline-offset: 0.32em", bodies[0])

    def test_legend_status_terms_stay_tag_sized(self):
        css = assets._COMMENT.sub("", CSS)
        dt = " ".join(self._rule_bodies("dl.legend dt"))
        self.assertIn("align-self: start", dt)
        self.assertIn("justify-self: start", dt)
        # no rule on a legend dt may zero the tag's inline padding
        for _sel, body in re.findall(r"([^{}]*dl\.legend dt[^{}]*)\{([^}]*)\}", css):
            self.assertNotRegex(body, r"(?<![-\w])padding\s*:")
            self.assertNotIn("padding-inline", body)

    def test_status_forced_colours_rules_remain(self):
        css = assets._COMMENT.sub("", CSS)
        forced = " ".join(b for p, b in media_blocks(css) if p == "(forced-colors: active)")
        self.assertRegex(forced, r"\.status::before\s*\{[^}]*CanvasText")
        self.assertRegex(forced, r"\.status-advisory::before\s*\{[^}]*CanvasText")

    def test_matrix_cells_are_vertically_centred(self):
        css = assets._COMMENT.sub("", CSS)
        rules = re.findall(r"([^{}]*\.matrix td[^{}]*)\{([^}]*)\}", css)
        self.assertTrue(any("vertical-align: middle" in body for _, body in rules))

    def test_matrix_vertical_header_query_is_consistent_with_other_queries(self):
        css = assets._COMMENT.sub("", CSS)
        query = [p for p, body in media_blocks(css) if "writing-mode" in body and ".matrix" in body]
        self.assertEqual(len(query), 1)
        self.assertRegex(query[0], r"max-width:\s*(47\.999|63\.999)rem")

    def test_matrix_marks_are_drawn_with_borders_not_backgrounds(self):
        css = assets._COMMENT.sub("", CSS)
        rules = re.findall(r"([^{}]*\.matrix td[^{}]*\.ctl-[^{}]*)\{([^}]*)\}", css)
        self.assertTrue(rules)
        for selector, body in rules:
            self.assertNotIn("background", body, selector)

    def test_no_hero_two_track_grid_remains(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertNotRegex(css, r"\.hero\s*\{[^}]*grid-template-columns")
        self.assertNotRegex(css, r"\.hero\s*\{[^}]*display:\s*grid")
        self.assertFalse([p for p, _b in media_blocks(css) if "80rem" in p])

    def test_hero_text_grid_only_at_wide(self):
        css = assets._COMMENT.sub("", CSS)
        wide = [b for p, b in media_blocks(css) if "min-width: 64rem" in p and ".hero-text" in b]
        self.assertEqual(len(wide), 1)
        self.assertRegex(wide[0], r"\.hero-text\s*\{[^}]*display:\s*grid")
        outside = css
        for _p, body in media_blocks(css):
            outside = outside.replace(body, "")
        self.assertNotRegex(outside, r"\.hero-text\s*\{[^}]*(display:\s*grid|grid-template)")

    def test_print_hero_text_block(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"\.hero-text\s*\{[^}]*display:\s*block")

    def test_focus_separator_is_middle_dot(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertRegex(
            css, r"\.focus span:not\(:last-child\)::after\s*\{[^}]*content:\s*'\\00B7'"
        )
        self.assertNotIn("span + span::before", css)

    def test_focus_terms_stack_on_phones(self):
        css = assets._COMMENT.sub("", CSS)
        narrow = re.search(r"@media \(max-width: 40rem\) \{\s*\.focus \{[^}]*\}[^@]*", css)
        self.assertIsNotNone(narrow)
        self.assertRegex(narrow.group(0), r"\.focus \{[^}]*flex-direction:\s*column")
        self.assertRegex(narrow.group(0), r"::after\s*\{[^}]*content:\s*none")

    def test_retired_svg_diagram_selectors_are_gone(self):
        css = assets._COMMENT.sub("", CSS)
        for pattern in (r"\.dg-", r"\.edge-", r"\.diagram-wide", r"\.diagram-narrow",
                        r"\.print-only", r"\.diagram\s*[{,.]"):
            self.assertNotRegex(css, pattern)
        self.assertNotRegex(PRINT, r"\.print-only|\.dg-|\.diagram\s*[{,]")

    def test_diagram_figure_is_an_inline_size_container(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertRegex(css, r"\.diagram-figure\s*\{[^}]*container-type:\s*inline-size")

    def container_blocks(self):
        css = assets._COMMENT.sub("", CSS)
        blocks = []
        for match in re.finditer(r"@container([^{]*)\{", css):
            end = assets._matching_brace(css, match.end() - 1)
            outside = css[: match.start()] + css[end:]
            blocks.append((match.group(1).strip(), css[match.end() : end], outside))
        return blocks

    def test_five_track_grid_only_inside_56rem_container_query(self):
        blocks = self.container_blocks()
        self.assertEqual(len(blocks), 1)
        prelude, body, outside = blocks[0]
        self.assertRegex(prelude, r"\(min-width:\s*56rem\)")
        self.assertRegex(
            body,
            r"\.pd\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s+minmax\(0,\s*1\.6fr\)"
            r"\s+minmax\(0,\s*1\.2fr\)\s+1\.25rem\s+minmax\(0,\s*1\.2fr\)",
        )
        self.assertRegex(body, r"\.pd\s*\{[^}]*align-items:\s*start")
        self.assertNotRegex(outside, r"\.pd\s*\{[^}]*columns:[^;}]*1\.25rem")
        self.assertNotRegex(outside, r"1\.6fr")

    def test_line_samples_use_the_specified_borders(self):
        css = assets._COMMENT.sub("", CSS)
        expected = {
            "serial": "4px solid var(--muted)", "ble": "2px dotted var(--muted)",
            "lan_tcp": "2px solid var(--muted)", "lan_udp": "2px dashed var(--muted)",
            "cloud_https": "5px double var(--ink)", "hacs": "2px dashed var(--ink)",
            "attested": "2px solid var(--ink)",
        }
        for kind, border in expected.items():
            self.assertRegex(
                css, rf"\.pd-line-{kind}\s*\{{\s*border-top:\s*{re.escape(border)}\s*;?\s*\}}", kind
            )

    def test_boundary_uses_the_boundary_token_and_dashes(self):
        css = assets._COMMENT.sub("", CSS)
        rules = re.findall(r"\.pd-boundary\s*\{([^}]*)\}", css)
        self.assertTrue(rules)
        joined = " ".join(rules)
        self.assertIn("2px dashed var(--boundary)", joined)
        self.assertIn("writing-mode: vertical-rl", joined)

    def test_index_table_details_column_has_fixed_width(self):
        css = assets._COMMENT.sub("", CSS)
        wide = [b for p, b in media_blocks(css) if "min-width: 40.0625rem" in p]
        self.assertTrue(wide)
        text = " ".join(wide)
        self.assertRegex(
            text, r"table\.stack\.index-table td:last-child[^{]*\{[^}]*width:\s*11rem"
        )
        self.assertRegex(
            text, r"table\.stack\.index-table td[^{]*\{[^}]*overflow-wrap:\s*break-word"
        )

    def test_diagram_table_not_given_details_width(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertNotRegex(css, r"#everything")
        for selector, body in re.findall(r"([^{}]+)\{([^}]*)\}", css):
            if "diagram-table" in selector:
                self.assertNotRegex(body, r"(?<![-\w])width:\s*11rem", selector)
            if re.search(r"td:last-child|th:last-child", selector) and re.search(
                r"(?<![-\w])width:", body
            ):
                self.assertIn("index-table", selector)

    def test_project_head_has_top_padding(self):
        css = assets._COMMENT.sub("", CSS)
        match = re.search(r"main > header\.project-head\s*\{[^}]*padding:\s*([\d.]+)rem", css)
        self.assertIsNotNone(match)
        self.assertGreater(float(match.group(1)), 0)
        self.assertRegex(css, r"\.project-head \.crumb a\s*\{[^}]*display:\s*inline-block")
        self.assertRegex(css, r"\.project-head \.crumb a\s*\{[^}]*padding-block")
        self.assertRegex(PRINT, r"main > header\.project-head\s*\{[^}]*padding:\s*0 0 4pt")

    def test_boundary_label_offset_clears_connector(self):
        blocks = self.container_blocks()
        self.assertEqual(len(blocks), 1)
        match = re.search(
            r"\.pd-boundary span\s*\{[^}]*(?<![-\w])top:\s*([\d.]+)rem", blocks[0][1]
        )
        self.assertIsNotNone(match)
        self.assertGreater(float(match.group(1)), 2.5)

    def test_diagram_name_lists_have_target_spacing(self):
        css = assets._COMMENT.sub("", CSS)
        for name in ("pd-users", "pd-names"):
            match = re.search(rf"\.{name}\s*\{{[^}}]*(?<![-\w])gap:\s*([\d.]+)rem", css)
            self.assertIsNotNone(match, name)
            self.assertGreaterEqual(float(match.group(1)), 0.5, name)
        self.assertRegex(
            css, r"\.pd-users a, \.pd-names a\s*\{[^}]*display:\s*inline-block[^}]*padding-block"
        )

    def test_connectors_and_forced_colours(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertRegex(css, r"\.pd-cloud::before\s*\{[^}]*5px double var\(--ink\)")
        forced = [b for p, b in media_blocks(css) if p == "(forced-colors: active)"]
        text = " ".join(forced)
        self.assertRegex(text, r"\.pd-line\s*\{[^}]*forced-color-adjust:\s*none[^}]*CanvasText")
        self.assertRegex(text, r"\.pd-boundary\s*\{[^}]*CanvasText")

    def test_tokens_have_exact_values(self):
        for name, value in LIGHT.items():
            self.assertEqual(self.light.get(name), value, f"light --{name}")
        for name, value in DARK.items():
            self.assertEqual(self.dark.get(name), value, f"dark --{name}")

    def test_contrast_on_bg_and_surface(self):
        for theme, props in (("light", self.light), ("dark", self.dark)):
            for ground in ("bg", "surface"):
                back = assets.parse_color(props[ground])
                for names, minimum in ((TEXT, 4.5), (GRAPHIC, 3.0)):
                    for name in names:
                        ratio = assets.contrast_ratio(assets.parse_color(props[name]), back)
                        self.assertGreaterEqual(ratio, minimum, f"{theme} --{name} on --{ground}")



class RecordCssTest(unittest.TestCase):
    def test_record_list_has_no_bullets(self):
        css = assets._COMMENT.sub("", CSS)
        self.assertRegex(css, r"ol\.record\s*\{[^}]*list-style:\s*none[^}]*padding:\s*0")

    def test_print_record_entries_do_not_break(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"ol\.record\s*>\s*li\s*\{[^}]*break-inside:\s*avoid")


class StackCaptionCssTest(unittest.TestCase):
    def test_stacked_table_caption_is_a_full_width_block(self):
        css = assets._COMMENT.sub("", CSS)
        narrow = css[css.index("@media (max-width: 40rem) {\n  table.stack"):]
        narrow = narrow[: narrow.index("\n}")]
        self.assertRegex(
            narrow, r"table\.stack caption\s*\{[^}]*display:\s*block[^}]*width:\s*100%"
        )


class ShellCssTest(unittest.TestCase):
    def setUp(self):
        self.css = assets._COMMENT.sub("", CSS)
        self.print_css = assets._COMMENT.sub("", PRINT)

    def at(self, prelude: str) -> str:
        return "\n".join(b for p, b in media_blocks(self.css) if p == prelude)

    def test_header_and_footer_share_content_max_width(self):
        self.assertRegex(
            self.css,
            r"\.site-header,\s*\.site-footer\s*\{[^}]*max-width:\s*68rem[^}]*"
            r"margin-inline:\s*max\(2rem,\s*\(100%\s*-\s*68rem\)\s*/\s*2\)",
        )
        self.assertNotRegex(self.css, r"\.site-header,\s*main,\s*\.site-footer")
        for width, gutter in (("63.999rem", "1.5rem"), ("40rem", "1rem")):
            block = self.at(f"(max-width: {width})")
            self.assertRegex(
                block, rf"\.site-header,\s*\.site-footer\s*\{{\s*margin-inline:\s*{gutter}"
            )
            self.assertRegex(block, rf"main\s*\{{\s*padding-inline:\s*{gutter}")

    def test_print_hides_footer_meta_list(self):
        # The links are hidden on paper; the "Facts collected" date (the first item) prints.
        self.assertRegex(
            self.print_css, r"\.site-footer ul\.meta li \+ li[^{}]*\{\s*display:\s*none"
        )
        self.assertNotRegex(self.print_css, r"\.site-footer ul\.meta\s*[,{]")
        self.assertNotIn(".site-footer p + p", self.print_css)

    def test_footer_flex_at_40rem(self):
        block = self.at("(min-width: 40rem)")
        self.assertRegex(
            block,
            r"\.site-footer\s*\{[^}]*display:\s*flex[^}]*justify-content:\s*space-between",
        )
        self.assertRegex(block, r"\.site-footer a\s*\{[^}]*padding-block:\s*0\.5rem")

    LONG = r"#register,\s*#controls,\s*\.security-diagram \.diagram-table\s*\{"

    def test_security_long_sections_use_content_visibility(self):
        self.assertRegex(
            CSS,
            self.LONG
            + r"[^}]*content-visibility:\s*auto;[^}]*contain-intrinsic-size:\s*auto 80rem",
        )

    def test_print_restores_content_visibility(self):
        self.assertRegex(self.print_css, self.LONG + r"[^}]*content-visibility:\s*visible")

    def test_nav_targets_stay_44px(self):
        self.assertRegex(self.css, r"(?m)^nav a\s*\{[^}]*min-height:\s*2\.75rem")

    def test_no_box_shadow_anywhere(self):
        self.assertNotIn("box-shadow", self.css)
        self.assertNotIn("box-shadow", self.print_css)

    def test_current_nav_marked_with_border(self):
        block = self.at("(max-width: 40rem)")
        self.assertRegex(
            block,
            r'nav a\[aria-current="page"\]\s*\{[^}]*border-bottom-color:\s*var\(--ink\)',
        )
        self.assertRegex(block, r"nav a\s*\{[^}]*border-bottom:\s*2px solid transparent")
        # Labels keep a column gap on phones; with gap 0 they ran together at 360px.
        self.assertRegex(block, r"nav ul\s*\{[^}]*gap:\s*0 1rem")

    def test_forced_colors_hide_idle_nav_borders(self):
        css = assets._COMMENT.sub("", CSS)
        block = css[css.index("@media (forced-colors: active) {\n  nav a"):]
        self.assertRegex(
            block, r'nav a:not\(\[aria-current="page"\]\)\s*\{[^}]*border-bottom-color:\s*Canvas'
        )

    def test_brand_role_hidden_on_phones_and_print(self):
        self.assertRegex(self.at("(max-width: 40rem)"), r"\.brand-role\s*\{\s*display:\s*none")
        self.assertRegex(self.print_css, r"\.brand-role[^{]*\{[^}]*display:\s*none")
        self.assertRegex(self.css, r"(?m)^body\s*\{[^}]*border-top:\s*3px solid var\(--ink\)")


if __name__ == "__main__":
    unittest.main()

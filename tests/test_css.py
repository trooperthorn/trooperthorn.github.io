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

    def test_home_hide_rule_is_scoped_to_the_home_page(self):
        css = assets._COMMENT.sub("", PRINT)
        for match in re.finditer(r"([^{}]*)\{([^}]*display:\s*none[^}]*)\}", css):
            for selector in match.group(1).split(","):
                if re.search(r"#(claims|how|everything|contact)", selector):
                    self.assertTrue(selector.strip().startswith(".hero ~ "), selector)

    def test_matrix_header_is_not_sticky_in_print(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"\.matrix thead th[^{}]*\{[^}]*position:\s*static")

    def test_reaches_line_prints_at_body_size(self):
        css = assets._COMMENT.sub("", PRINT)
        self.assertRegex(css, r"\.row \.reaches[^{}]*\{[^}]*font-size:\s*9\.5pt")

    def test_page_rule_sets_margins_and_no_size(self):
        css = assets._COMMENT.sub("", PRINT)
        page = re.search(r"@page\s*\{([^}]*)\}", css)
        self.assertIsNotNone(page)
        self.assertIn("margin: 15mm 16mm 16mm", page.group(1))
        self.assertNotIn("size", page.group(1))

    def test_print_only_is_hidden_on_screen_and_shown_in_print(self):
        self.assertRegex(CSS, r"\.print-only\s*\{\s*display:\s*none")
        self.assertRegex(PRINT, r"\.print-only\s*\{\s*display:\s*block")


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

    def test_hero_two_track_grid_only_inside_80rem_media_query(self):
        css = assets._COMMENT.sub("", CSS)
        wide = [b for p, b in media_blocks(css) if re.fullmatch(r"\(min-width:\s*80rem\)", p)]
        self.assertEqual(len(wide), 1)
        self.assertRegex(wide[0], r"\.hero\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*5fr\)")
        outside = css
        for _prelude, body in media_blocks(css):
            outside = outside.replace(body, "")
        self.assertNotRegex(outside, r"\.hero\s*\{[^}]*grid-template-columns")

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


if __name__ == "__main__":
    unittest.main()

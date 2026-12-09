"""Pre-build gate tests: COMPLETE, LINK, DIAGRAM, IMAGE-HASH, FONT-HASH, OG-IMAGE, CONTRAST,
FRESH."""

import contextlib
import hashlib
import io
import struct
import tomllib
import unittest
import zlib
from datetime import UTC, datetime
from pathlib import Path

import check
from sitelib import assets, content

from tests.test_check_pre import DEMO, PreCase, run


def make_png(width: int, height: int) -> bytes:
    """A valid all-black grayscale PNG of the given size."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\x00" + bytes(width)) * height
    return (
        assets.PNG_SIGNATURE
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


FONT = b"not really a font"
FONT_SHA = hashlib.sha256(FONT).hexdigest()
CSS = "static/site.css"
SERIAL_EDGE = '[[transports]]\nkind = "serial"\nto = "Demo panel"\nlabel = "RS-232"\n\n'
CLOUD_EDGE = '[[transports]]\nkind = "cloud_https"\nto = "Vendor API"\naux = true\n'
REPO_ROOT = Path(__file__).resolve().parent.parent
BLE_EDGE = '[[transports]]\nkind = "ble"\nto = "Beacon"\n\n'


def run_strict(root: Path, now: datetime) -> tuple[int, list[str]]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = check.main(["--pre", "--strict", "--root", str(root)], now=now)
    return code, out.getvalue().splitlines()


class EstateCase(PreCase):
    def set_manifest(self, **fields) -> None:
        def mutate(facts):
            facts["repos"]["ha_int_demo"]["manifest"].update(fields)

        self.edit_facts(mutate)

    def write_fonts(self, lock: str | None = None) -> Path:
        folder = self.root / "static" / "fonts"
        folder.mkdir(parents=True)
        (folder / "plex.woff2").write_bytes(FONT)
        (folder / "OFL.txt").write_text("licence\n", encoding="utf-8", newline="\n")
        text = f"{FONT_SHA}  plex.woff2\n" if lock is None else lock
        (folder / "LOCK").write_text(text, encoding="utf-8", newline="\n")
        return folder


class CompleteTest(EstateCase):
    def test_public_repo_neither_shown_nor_excluded(self):
        self.edit_facts(lambda f: f["public_repos"].append("ha_int_new"))
        lines = self.assert_only("COMPLETE")
        self.assertEqual(len(lines), 1)
        self.assertIn("ha_int_new", lines[0])

    def test_repo_both_shown_and_excluded(self):
        path = self.root / "content" / "excluded.toml"
        text = path.read_text(encoding="utf-8")
        extra = '\n[[repo]]\nname = "ha_int_demo_fork"\nreason = "trivial-fork"\n'
        path.write_text(text + extra, encoding="utf-8", newline="\n")
        lines = self.assert_only("COMPLETE")
        self.assertTrue(any("both shown and excluded" in line for line in lines))

    def test_excluded_repo_must_be_public(self):
        self.edit_facts(lambda f: f["public_repos"].remove("ha_int_scratch"))
        lines = self.assert_only("COMPLETE")
        self.assertIn("not in public_repos", lines[0])

    def test_shown_repo_must_be_public(self):
        self.edit_facts(lambda f: f["public_repos"].remove("ha_int_demo_fork"))
        lines = self.assert_only("COMPLETE")
        self.assertIn("ha_int_demo_fork", lines[0])


class LinkTest(EstateCase):
    def test_link_to_excluded_repo(self):
        old = "https://github.com/trooperthorn/ha_int_demo)"
        self.edit(DEMO, old, "https://github.com/trooperthorn/ha_int_scratch)")
        lines = self.assert_only("LINK")
        self.assertIn("excluded repository", lines[0])

    def test_link_to_missing_path_at_pinned_sha(self):
        self.edit(DEMO, "docs/security.md", "docs/gone.md")
        lines = self.assert_only("LINK")
        self.assertIn("docs/gone.md", lines[0])

    def test_link_to_path_marked_missing_in_facts(self):
        paths = {"docs/security.md": False}
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"]["paths"].update(paths))
        self.assertIn("missing", self.assert_only("LINK")[0])

    def test_link_to_path_with_hygiene_finding(self):
        finding = {"rule": "rfc1918", "path": "docs/security.md"}
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"]["hygiene"].append(finding))
        lines = self.assert_only("LINK")
        self.assertIn("hygiene", lines[0])

    def test_decision_anchor_present_passes(self):
        code, lines = run(self.root)
        self.assertEqual((code, lines), (0, []))

    def test_decision_anchor_absent_is_one_problem(self):
        self.edit_facts(
            lambda f: f["repos"]["ha_int_demo"]["headings"].update(
                {"docs/decisions/001-serial.md": ["why-serial"]}
            )
        )
        lines = self.assert_only("LINK")
        self.assertEqual(len(lines), 1)
        self.assertIn("demo-panel", lines[0])
        self.assertIn("docs/decisions/001-serial.md", lines[0])
        self.assertIn("context", lines[0])

    def test_prose_link_to_blob_with_hygiene_finding(self):
        url = "https://github.com/trooperthorn/ha_int_demo/blob/0123456789abcdef/docs/x.md"
        self.edit(DEMO, "https://github.com/trooperthorn/ha_int_demo)", url + ")")
        finding = {"rule": "cgnat", "path": "docs/x.md"}
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"]["hygiene"].append(finding))
        self.assertIn("hygiene", self.assert_only("LINK")[0])

    def test_prose_link_host_not_allowlisted(self):
        self.edit(DEMO, "https://github.com/trooperthorn/ha_int_demo)", "https://example.org/x)")
        lines = self.assert_only("LINK")
        self.assertIn("not allowed", lines[0])

    def test_site_copy_link_host_not_allowlisted(self):
        self.edit("content/site.toml", "https://www.linkedin.com/in/example)", "http://evil.test/)")
        self.assertIn("not allowed", self.assert_only("LINK")[0])


class DiagramTest(EstateCase):
    def test_cloud_polling_without_cloud_edge_fails(self):
        self.set_manifest(iot_class="cloud_polling")
        self.edit(DEMO, CLOUD_EDGE, "")
        lines = self.assert_only("DIAGRAM")
        self.assertIn("needs a cloud_https", lines[0])

    def test_cloud_polling_with_cloud_edge_passes(self):
        self.set_manifest(iot_class="cloud_polling")
        self.assertEqual(run(self.root), (0, []))

    def test_local_push_with_cloud_edge_fails_unless_aux(self):
        self.set_manifest(iot_class="local_push")
        self.assertEqual(run(self.root), (0, []))
        self.edit(DEMO, "to = \"Vendor API\"\naux = true", 'to = "Vendor API"')
        self.assertIn("not marked aux", self.assert_only("DIAGRAM")[0])

    def test_serialx_without_serial_edge_fails(self):
        self.set_manifest(requirements=["serialx>=1.0"])
        self.edit(DEMO, SERIAL_EDGE, "")
        self.assertIn("no serial transport", self.assert_only("DIAGRAM")[0])

    def test_bluetooth_adapters_without_ble_edge_fails(self):
        self.set_manifest(dependencies=["bluetooth_adapters"])
        self.assertIn("no ble transport", self.assert_only("DIAGRAM")[0])

    def test_bluetooth_adapters_with_ble_edge_passes(self):
        self.set_manifest(dependencies=["bluetooth_adapters"])
        self.edit(DEMO, CLOUD_EDGE, BLE_EDGE + CLOUD_EDGE)
        self.assertEqual(run(self.root), (0, []))

    def test_project_without_manifest_is_skipped(self):
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"].update(manifest=None))
        self.edit(DEMO, SERIAL_EDGE, "")
        self.assertEqual(run(self.root), (0, []))


class ImageHashTest(EstateCase):
    def test_hash_mismatch(self):
        self.edit(DEMO, "0" * 64, "1" * 64)
        self.assertIn("does not match", self.assert_only("IMAGE-HASH")[0])

    def test_hash_missing_from_facts(self):
        self.edit_facts(lambda f: f["repos"]["ha_int_demo"]["images"].clear())
        self.assertIn("no hash", self.assert_only("IMAGE-HASH")[0])


class ShippedFontsTest(unittest.TestCase):
    REPO = Path(__file__).resolve().parent.parent
    EXPECTED = {
        "IBMPlexMono-Regular-Latin1.woff2": (
            "e8993d946649b9d01abb1ed06d574b19d8ea3e66b5c3948602db335c44c18e56"
        ),
        "IBMPlexSansVar-Roman-Latin1.woff2": (
            "c9b893129ff599a5ac0e396344631ba5814bec464b5616b985bdc294c82b44e9"
        ),
    }

    def test_font_hash_passes_on_the_real_repo(self):
        self.assertEqual(assets.check_font_hash(self.REPO), [])

    def test_lock_lists_exactly_the_two_woff2_files(self):
        text = (self.REPO / "static" / "fonts" / "LOCK").read_text(encoding="utf-8")
        lines = [f"{digest}  {name}" for name, digest in sorted(self.EXPECTED.items())]
        self.assertEqual(text, "\n".join(lines) + "\n")


class FontHashTest(EstateCase):
    def test_no_fonts_directory_passes(self):
        self.assertEqual(run(self.root), (0, []))

    def test_locked_fonts_pass_and_exempt_files_are_ignored(self):
        self.write_fonts()
        self.assertEqual(run(self.root), (0, []))

    def test_hash_mismatch(self):
        folder = self.write_fonts()
        (folder / "plex.woff2").write_bytes(FONT + b"x")
        self.assertIn("does not match", self.assert_only("FONT-HASH")[0])

    def test_unlisted_font(self):
        folder = self.write_fonts()
        (folder / "extra.woff2").write_bytes(b"x")
        self.assertIn("extra.woff2 is not listed", self.assert_only("FONT-HASH")[0])

    def test_listed_font_missing(self):
        self.write_fonts(f"{FONT_SHA}  plex.woff2\n{FONT_SHA}  gone.woff2\n")
        self.assertIn("gone.woff2", self.assert_only("FONT-HASH")[0])

    def test_malformed_lock_line(self):
        self.write_fonts("plex.woff2 abc\n")
        lines = self.assert_only("FONT-HASH")
        self.assertTrue(any("not 'sha256  filename'" in line for line in lines))


class OgImageTest(EstateCase):
    def write_image(self, png: bytes, lock: str | None = None) -> None:
        static = self.root / "static"
        static.mkdir(exist_ok=True)
        (static / "og-card.png").write_bytes(png)
        digest = hashlib.sha256(png).hexdigest()
        text = f"{digest}  og-card.png\n" if lock is None else lock
        (static / "IMAGES.LOCK").write_text(text, encoding="utf-8", newline="\n")

    def test_og_image_absent_passes(self):
        self.assertEqual(run(self.root), (0, []))

    def test_og_image_locked_and_sized_passes(self):
        self.write_image(make_png(1200, 630))
        self.assertEqual(run(self.root), (0, []))

    def test_og_image_hash_mismatch_fails(self):
        self.write_image(make_png(1200, 630), lock=f"{'0' * 64}  og-card.png\n")
        self.assertIn("does not match", self.assert_only("OG-IMAGE")[0])

    def test_og_image_wrong_dimensions_fails(self):
        self.write_image(make_png(1, 1))
        found = self.assert_only("OG-IMAGE")
        self.assertEqual(len(found), 1)
        self.assertIn("1x1, needs 1200x630", found[0])

    def test_og_image_lock_entry_without_file_fails(self):
        (self.root / "static").mkdir(exist_ok=True)
        lock = self.root / "static" / "IMAGES.LOCK"
        lock.write_text(f"{'0' * 64}  og-card.png\n", encoding="utf-8", newline="\n")
        self.assertIn("og-card.png but the file is missing", self.assert_only("OG-IMAGE")[0])

    def test_og_image_png_without_lock_entry_fails(self):
        self.write_image(make_png(1200, 630), lock="")
        self.assertIn("not listed in IMAGES.LOCK", self.assert_only("OG-IMAGE")[0])

    def test_og_image_over_five_megabytes_fails(self):
        png = make_png(1200, 630) + bytes(assets.MAX_IMAGE_BYTES)
        self.write_image(png)
        self.assertIn("over 5 MB", self.assert_only("OG-IMAGE")[0])

    def test_og_image_not_a_png_fails(self):
        self.write_image(b"not a png at all, just text bytes")
        self.assertIn("not a PNG", self.assert_only("OG-IMAGE")[0])

    def test_og_image_passes_on_the_real_repo(self):
        self.assertEqual(assets.check_static_image_hash(REPO_ROOT), [])


class ContrastTest(EstateCase):
    def test_low_contrast_text_in_light_theme(self):
        self.edit(CSS, "--muted: #595959", "--muted: #999999")
        lines = self.assert_only("CONTRAST")
        self.assertEqual(len(lines), 1)
        self.assertIn("light: --muted", lines[0])

    def test_low_contrast_status_in_dark_theme(self):
        self.edit(CSS, "--status-intent: #f0a65a", "--status-intent: #202020")
        self.assertIn("dark: --status-intent", self.assert_only("CONTRAST")[0])

    def test_graphic_pair_needs_three_to_one(self):
        self.edit(CSS, "--boundary: #c00000", "--boundary: #f0b0b0")
        self.assertIn("needs 3.0:1", self.assert_only("CONTRAST")[0])

    def test_dark_block_missing(self):
        css = (self.root / CSS).read_text(encoding="utf-8")
        (self.root / CSS).write_text(css.split("@media")[0], encoding="utf-8", newline="\n")
        self.assertIn("no @media", self.assert_only("CONTRAST")[0])

    def test_css_missing(self):
        (self.root / CSS).unlink()
        self.assertIn("cannot read", self.assert_only("CONTRAST")[0])

    def test_missing_token(self):
        self.edit(CSS, "  --link: #0b3d91;\n", "")
        self.assertIn("--link is missing", self.assert_only("CONTRAST")[0])


class ContrastMathTest(unittest.TestCase):
    def test_black_on_white_is_21(self):
        self.assertAlmostEqual(assets.contrast_ratio((0, 0, 0), (255, 255, 255)), 21.0, places=6)

    def test_same_colour_is_1(self):
        self.assertAlmostEqual(assets.contrast_ratio((9, 9, 9), (9, 9, 9)), 1.0)

    def test_777_on_white_is_about_4_48(self):
        ratio = assets.contrast_ratio(assets.parse_color("#777"), (255, 255, 255))
        self.assertAlmostEqual(ratio, 4.48, places=2)
        self.assertLess(ratio, assets.TEXT_RATIO)

    def test_767676_on_white_just_passes(self):
        ratio = assets.contrast_ratio(assets.parse_color("#767676"), (255, 255, 255))
        self.assertGreaterEqual(ratio, assets.TEXT_RATIO)

    def test_parse_color(self):
        self.assertEqual(assets.parse_color("#fff"), (255, 255, 255))
        self.assertEqual(assets.parse_color(" #0A0b0C "), (10, 11, 12))
        for bad in ("red", "#12", "#ggg", "rgb(1,2,3)", ""):
            self.assertIsNone(assets.parse_color(bad))


class FreshTest(EstateCase):
    def test_stale_facts_fail_only_with_strict(self):
        now = datetime(2027, 1, 20, tzinfo=UTC)
        self.assertEqual(run(self.root), (0, []))
        code, lines = run_strict(self.root, now)
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("FRESH data/facts.json: "), lines)

    def test_fresh_facts_pass_strict(self):
        self.assertEqual(run_strict(self.root, datetime(2026, 12, 7, tzinfo=UTC)), (0, []))

    def test_boundary_is_twenty_one_days(self):
        self.assertEqual(run_strict(self.root, datetime(2026, 12, 27, 18, tzinfo=UTC)), (0, []))
        code, _ = run_strict(self.root, datetime(2026, 12, 27, 18, 0, 1, tzinfo=UTC))
        self.assertEqual(code, 1)

    def test_naive_now_is_taken_as_utc(self):
        self.assertEqual(run_strict(self.root, datetime(2026, 12, 7)), (0, []))

    def test_unparseable_collected_at(self):
        self.edit_facts(lambda f: f.update(collected_at="yesterday"))
        code, lines = run_strict(self.root, datetime(2026, 12, 7, tzinfo=UTC))
        self.assertEqual(code, 1)
        self.assertIn("FRESH", lines[0])


FORK = "content/projects/demo-fork.toml"
EXTRA_CLAIM = (
    '\n[[claim]]\nid = "extra"\ncontrol = "audit"\nstatus = "{status}"\n'
    'text = "Extra."\nrank = {rank}\n'
)


class RankTest(EstateCase):
    def add_claim(self, rel: str, status: str, rank: int) -> None:
        path = self.root / rel
        text = path.read_text(encoding="utf-8") + EXTRA_CLAIM.format(status=status, rank=rank)
        path.write_text(text, encoding="utf-8", newline="\n")

    def test_duplicate_rank_across_projects_is_one_schema_problem(self):
        self.add_claim(FORK, "enforced", 1)  # the demo panel already holds rank 1
        _, problems = content.load_content(self.root)
        self.assertEqual([p.rule for p in problems], ["SCHEMA"])
        self.assertIn(DEMO, problems[0].message)
        self.assertIn(FORK, problems[0].message)

    def test_rank_on_best_effort_claim_is_one_schema_problem(self):
        self.add_claim(FORK, "best_effort", 2)
        lines = self.assert_only("SCHEMA")
        self.assertEqual(len(lines), 1)
        self.assertIn("not enforced", lines[0])

    def test_unique_ranks_pass(self):
        _, problems = content.load_content(self.root)
        self.assertEqual(problems, [])


class SelfExcludedTest(EstateCase):
    def exclude(self, name: str, reason: str) -> None:
        path = self.root / "content" / "excluded.toml"
        entry = f'\n[[repo]]\nname = "{name}"\nreason = "{reason}"\n'
        text = path.read_text(encoding="utf-8") + entry
        path.write_text(text, encoding="utf-8", newline="\n")

    def test_self_entry_for_unpublished_site_repo_passes(self):
        self.exclude("trooperthorn.github.io", "self")
        self.assertEqual(run(self.root), (0, []))

    def test_self_entry_for_another_name_fails(self):
        self.exclude("some_other_repo", "self")
        lines = self.assert_only("COMPLETE")
        self.assertIn("some_other_repo", lines[0])

    def test_ordinary_excluded_repo_absent_from_public_repos_fails(self):
        self.exclude("ha_int_gone", "scaffold")
        self.assertIn("ha_int_gone", self.assert_only("COMPLETE")[0])

    def test_site_repo_with_other_reason_fails(self):
        self.exclude("trooperthorn.github.io", "scaffold")
        self.assert_only("COMPLETE")

    def test_self_entry_for_published_site_repo_passes(self):
        self.edit_facts(lambda f: f["public_repos"].append("trooperthorn.github.io"))
        self.exclude("trooperthorn.github.io", "self")
        self.assertEqual(run(self.root), (0, []))

    def test_published_site_repo_without_entry_fails(self):
        self.edit_facts(lambda f: f["public_repos"].append("trooperthorn.github.io"))
        lines = self.assert_only("COMPLETE")
        self.assertEqual(len(lines), 1)
        self.assertIn("trooperthorn.github.io", lines[0])


class RealExcludedTest(unittest.TestCase):
    """The real exclusion file classifies the site's own repository before a refresh sees it."""

    def load(self, name: str) -> dict:
        return tomllib.loads((REPO_ROOT / "content" / name).read_text(encoding="utf-8"))

    def test_real_site_repo_is_excluded_as_self(self):
        repo = self.load("site.toml")["person"]["site_repo"]
        reasons = [e.get("reason") for e in self.load("excluded.toml")["repo"] if e["name"] == repo]
        self.assertEqual(reasons, ["self"])

    def test_real_excluded_file_stays_sorted_ignoring_case(self):
        names = [e["name"] for e in self.load("excluded.toml")["repo"]]
        self.assertEqual(names, sorted(names, key=str.casefold))


if __name__ == "__main__":
    unittest.main()

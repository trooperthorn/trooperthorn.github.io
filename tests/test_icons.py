"""Raster icon tests: PNG structure, colours, determinism and the sizes attribute."""

import binascii
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from sitelib import icons


def chunks(data: bytes) -> list[tuple[bytes, bytes, int]]:
    assert data[:8] == icons.PNG_SIGNATURE
    found = []
    pos = 8
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
        found.append((kind, body, crc))
        pos += 12 + length
    return found


def pixels(data: bytes) -> tuple[int, list[bytes]]:
    parts = chunks(data)
    width = struct.unpack(">I", parts[0][1][:4])[0]
    raw = zlib.decompress(b"".join(body for kind, body, _ in parts if kind == b"IDAT"))
    stride = 1 + width * 3
    rows = [raw[i * stride + 1 : (i + 1) * stride] for i in range(len(raw) // stride)]
    return width, rows


def pixel(rows: list[bytes], x: int, y: int) -> tuple[int, int, int]:
    return tuple(rows[y][x * 3 : x * 3 + 3])


class IconTest(unittest.TestCase):
    def test_ihdr_dimensions(self):
        for size, name in ((192, icons.FAVICON_NAME), (180, icons.TOUCH_NAME)):
            with tempfile.TemporaryDirectory() as tmp:
                icons.write_icons(Path(tmp))
                data = (Path(tmp) / "static" / name).read_bytes()
            kind, body, _ = chunks(data)[0]
            self.assertEqual(kind, b"IHDR")
            self.assertEqual(struct.unpack(">II", body[:8]), (size, size))
            self.assertEqual(body[8:], bytes([8, 2, 0, 0, 0]))

    def test_chunk_crcs_are_valid_and_png_ends_with_iend(self):
        for size in (icons.FAVICON_SIZE, icons.TOUCH_SIZE):
            parts = chunks(icons.render_icon(size))
            for kind, body, crc in parts:
                self.assertEqual(binascii.crc32(kind + body) & 0xFFFFFFFF, crc, kind)
            self.assertEqual(parts[-1][0], b"IEND")

    def test_deterministic_across_calls_and_writes(self):
        self.assertEqual(icons.render_icon(192), icons.render_icon(192))
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            icons.write_icons(Path(one))
            icons.write_icons(Path(two))
            for name in (icons.FAVICON_NAME, icons.TOUCH_NAME):
                self.assertEqual(
                    (Path(one) / "static" / name).read_bytes(),
                    (Path(two) / "static" / name).read_bytes(),
                )

    def test_corner_is_brand_blue_and_centre_column_has_white(self):
        for size in (icons.FAVICON_SIZE, icons.TOUCH_SIZE):
            width, rows = pixels(icons.render_icon(size))
            self.assertEqual(width, size)
            for x, y in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
                self.assertEqual(pixel(rows, x, y), icons.BRAND_BLUE)
            column = {pixel(rows, size // 2, y) for y in range(size)}
            self.assertIn(icons.WHITE, column)
            self.assertIn(icons.BRAND_BLUE, column)

    def test_mark_is_centred(self):
        for size in (icons.FAVICON_SIZE, icons.TOUCH_SIZE):
            _, rows = pixels(icons.render_icon(size))
            xs = [x for row in rows for x in range(size) if pixel([row], x, 0) == icons.WHITE]
            self.assertEqual(min(xs), size - 1 - max(xs))
            ys = [y for y in range(size) if icons.WHITE in {pixel(rows, x, y) for x in range(size)}]
            self.assertGreater(min(ys), 0)
            self.assertGreater(size - 1 - max(ys), 0)

    def test_colours_match_the_svg(self):
        svg = (Path(__file__).resolve().parent.parent / "static" / "favicon.svg").read_text(
            encoding="utf-8"
        )
        self.assertIn("#" + bytes(icons.BRAND_BLUE).hex(), svg)
        self.assertIn("#" + bytes(icons.WHITE).hex(), svg)

    def test_sizes_attribute_is_computed_from_the_width(self):
        width, _ = pixels(icons.render_icon(icons.FAVICON_SIZE))
        self.assertEqual(icons.FAVICON_SIZES, f"{width}x{width}")

    def test_too_small_size_is_rejected(self):
        with self.assertRaises(ValueError):
            icons.render_icon(8)


if __name__ == "__main__":
    unittest.main()

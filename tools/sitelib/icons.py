"""Raster icons drawn from the static/favicon.svg geometry, with zlib, struct and crc32 only.

favicon.svg is a brand-blue square with a white T made of two rectangles on a 16 unit grid.
The same rectangles are drawn here at an integer scale, so the PNGs match the SVG exactly and
the bytes are deterministic (no timestamps, fixed compression level, one filter type).
"""

import binascii
import struct
import zlib
from pathlib import Path

BRAND_BLUE = (0x0B, 0x3D, 0x91)  # the fill of the square in static/favicon.svg
WHITE = (0xFF, 0xFF, 0xFF)  # the fill of the T in static/favicon.svg
GRID = 16  # the SVG viewBox is GRID by GRID
# The T as (x, y, width, height) rectangles on the grid: path "M3 4h10v2H9v6H7V6H3z".
T_RECTS = ((3, 4, 10, 2), (7, 6, 2, 6))

FAVICON_SIZE = 192
FAVICON_NAME = "favicon-192.png"
TOUCH_SIZE = 180
TOUCH_NAME = "apple-touch-icon.png"
FAVICON_SIZES = f"{FAVICON_SIZE}x{FAVICON_SIZE}"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = binascii.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def render_icon(size: int) -> bytes:
    """Return PNG bytes of the mark at the largest integer scale that fits, centred.

    The margin around the grid is brand blue, the same as the SVG square, so the T stays centred.
    """
    scale = size // GRID
    if scale < 1:
        raise ValueError(f"icon size {size} is smaller than the {GRID} unit grid")
    offset = (size - GRID * scale) // 2
    white = [[False] * size for _ in range(size)]
    for x, y, w, h in T_RECTS:
        for row in range(offset + y * scale, offset + (y + h) * scale):
            for col in range(offset + x * scale, offset + (x + w) * scale):
                white[row][col] = True
    blue_px = bytes(BRAND_BLUE)
    white_px = bytes(WHITE)
    raw = bytearray()
    for row in white:
        raw.append(0)  # filter type None
        raw += b"".join(white_px if on else blue_px for on in row)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _chunk(b"IEND", b"")
    )


def write_icons(out: Path) -> None:
    """Write the raster icons into out/static."""
    target = out / "static"
    target.mkdir(parents=True, exist_ok=True)
    (target / FAVICON_NAME).write_bytes(render_icon(FAVICON_SIZE))
    (target / TOUCH_NAME).write_bytes(render_icon(TOUCH_SIZE))

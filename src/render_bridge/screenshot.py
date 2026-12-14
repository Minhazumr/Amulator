"""Pure-stdlib minimal PNG generator for Phase 0 screenshot stub."""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import struct
import zlib
from typing import Any


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    body = chunk_type + data
    crc = zlib.crc32(body) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + body + struct.pack(">I", crc)


def encode_solid_png(width: int, height: int, rgb: tuple[int, int, int] = (244, 246, 250)) -> bytes:
    """Encode a valid solid-color RGB PNG using only Python stdlib (zlib + struct)."""
    if width < 1 or height < 1:
        raise ValueError(f"PNG dimensions must be >= 1, got {width}x{height}")

    r, g, b = (c & 0xFF for c in rgb)
    row = b"\x00" + bytes((r, g, b)) * width
    raw_scanlines = row * height
    compressed = zlib.compress(raw_scanlines, level=6)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def render_stub_png(width: int, height: int) -> dict[str, Any]:
    """Return a ScreenshotArtifact-compliant dict for the Phase 0 stub."""
    png_bytes = encode_solid_png(width, height)
    sha256 = hashlib.sha256(png_bytes).hexdigest()
    b64 = base64.b64encode(png_bytes).decode("ascii")
    captured_at = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "format": "png",
        "mime_type": "image/png",
        "width": width,
        "height": height,
        "bytes": len(png_bytes),
        "sha256": sha256,
        "data_base64": b64,
        "captured_at": captured_at,
    }

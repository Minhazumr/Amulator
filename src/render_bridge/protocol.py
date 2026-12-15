"""Length-prefixed JSON-RPC framing for host <-> JVM worker (contract).

Wire format: 4-byte big-endian unsigned length + UTF-8 JSON object.
Worker stdout is reserved for frames; app/worker logs go to stderr.
This module is the host-side reference implementation the future JVM
worker must match byte-for-byte. No process is spawned here.
"""

from __future__ import annotations

import json
import struct
from typing import Any

MAX_FRAME_BYTES = 16 * 1024 * 1024
_HEADER = struct.Struct(">I")

WORKER_METHODS = (
    # load_fixture: transcribed-tree fixture lane (no Android executed);
    # load_bundle is the real render-bundle path (M1-M3, not implemented).
    "handshake", "load_fixture", "load_bundle", "list_screens", "render_screen", "act",
    "screenshot", "set_env", "snapshot", "reset", "assert", "logs",
    "shutdown",
)


class FrameError(Exception):
    """Malformed/oversized frame; the worker connection must be dropped."""


def encode_frame(message: dict[str, Any]) -> bytes:
    payload = json.dumps(message, separators=(",", ":"), ensure_ascii=False)
    body = payload.encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise FrameError(f"Frame {len(body)} bytes exceeds cap {MAX_FRAME_BYTES}")
    return _HEADER.pack(len(body)) + body


def make_request(req_id: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method not in WORKER_METHODS:
        raise FrameError(f"Unknown worker method: {method!r}")
    return {"id": req_id, "method": method, "params": params}


class FrameDecoder:
    """Incremental decoder tolerating arbitrary chunk boundaries."""

    def __init__(self, max_frame_bytes: int = MAX_FRAME_BYTES):
        self._buf = bytearray()
        self._max = max_frame_bytes

    def feed(self, chunk: bytes) -> list[dict[str, Any]]:
        self._buf.extend(chunk)
        out: list[dict[str, Any]] = []
        while len(self._buf) >= _HEADER.size:
            (length,) = _HEADER.unpack(self._buf[: _HEADER.size])
            if length == 0 or length > self._max:
                raise FrameError(f"Invalid frame length {length} (cap {self._max})")
            if len(self._buf) < _HEADER.size + length:
                break
            body = bytes(self._buf[_HEADER.size : _HEADER.size + length])
            del self._buf[: _HEADER.size + length]
            try:
                msg = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise FrameError(f"Frame is not UTF-8 JSON: {exc}") from exc
            if not isinstance(msg, dict):
                raise FrameError("Frame JSON must be an object")
            out.append(msg)
        return out

    @property
    def buffered_bytes(self) -> int:
        return len(self._buf)

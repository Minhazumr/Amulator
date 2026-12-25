"""Length-prefixed JSON-RPC framing for host <-> JVM worker (contract).

Wire format: 4-byte big-endian unsigned length + UTF-8 JSON object.
Worker stdout is reserved for frames; app/worker logs go to stderr.
This module is the host-side reference implementation the future JVM
worker must match byte-for-byte. No process is spawned here.
"""

from __future__ import annotations

import json
import re
import struct
import uuid
from typing import Any

from .selector import ERROR_CATEGORIES

MAX_FRAME_BYTES = 16 * 1024 * 1024
_HEADER = struct.Struct(">I")
_AUDIT_ID_RE = re.compile(r"^aud_[a-zA-Z0-9_-]{8,64}$")
_SESSION_ID_RE = re.compile(r"^ses_[a-zA-Z0-9_-]{8,64}$")
_VALID_MODES = frozenset({"render", "emulator", "device", "none"})
_VALID_CATEGORIES = frozenset(ERROR_CATEGORIES.values())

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


def normalize_worker_error(
    err: Any,
    *,
    mode: str = "render",
    method: str | None = None,
) -> dict[str, Any]:
    """Normalize a jvm-render worker error (old, canonical, or malformed) into StructuredError."""
    safe_mode = mode if isinstance(mode, str) and mode in _VALID_MODES else "render"
    safe_method_arg = method if isinstance(method, str) and method else None

    if not isinstance(err, dict):
        details: dict[str, Any] = {
            "malformed_error": True,
            "raw_type": type(err).__name__,
        }
        if safe_method_arg:
            details["method"] = safe_method_arg
        return {
            "code": "INTERNAL_ERROR",
            "category": "internal",
            "retryable": False,
            "mode": safe_mode,
            "capability_gap": None,
            "message": f"Malformed worker error payload (expected object, got {type(err).__name__}).",
            "hint": "Inspect worker stderr logs and JSON-RPC framing.",
            "audit_id": f"aud_{uuid.uuid4().hex[:16]}",
            "details": details,
        }

    raw_details = err.get("details")
    if isinstance(raw_details, dict):
        details = dict(raw_details)
    elif raw_details is None:
        details = {}
    else:
        details = {"malformed_details_type": type(raw_details).__name__}

    raw_method = err.get("method") if isinstance(err.get("method"), str) and err.get("method") else None
    if raw_method is None and isinstance(details.get("method"), str) and details["method"]:
        raw_method = details["method"]
    if raw_method is None:
        raw_method = safe_method_arg

    raw_code_val = err.get("code")
    raw_code = raw_code_val if isinstance(raw_code_val, str) and raw_code_val else None
    raw_hint = err.get("hint") if isinstance(err.get("hint"), str) else ""
    raw_msg = err.get("message") if isinstance(err.get("message"), str) else ""

    if raw_code == "NOT_IMPLEMENTED_YET":
        code = "CAPABILITY_UNSUPPORTED"
        category = "capability"
        retryable = False
        raw_gap = err.get("capability_gap")
        gap = (
            raw_gap
            if isinstance(raw_gap, str) and raw_gap
            else (f"{raw_method}_unimplemented" if raw_method else "stub_unimplemented")
        )
        message = raw_msg or (
            f"Worker method '{raw_method}' is not implemented yet in jvm-render."
            if raw_method
            else "Worker method is not implemented yet in jvm-render."
        )
        hint = raw_hint or "Wait for Robolectric worker implementation or use fixture mode."
    elif raw_code == "WORKER_METHOD_UNKNOWN":
        code = "INVALID_ARGUMENT"
        category = "validation"
        retryable = False
        gap = None
        message = raw_msg or (
            f"Unknown worker method '{raw_method}'."
            if raw_method
            else "Unknown worker method."
        )
        hint = raw_hint or f"Use one of: {', '.join(WORKER_METHODS)}."
    elif raw_code in ERROR_CATEGORIES:
        code = raw_code
        raw_cat = err.get("category")
        category = (
            raw_cat
            if isinstance(raw_cat, str) and raw_cat in _VALID_CATEGORIES
            else ERROR_CATEGORIES[code]
        )
        raw_retry = err.get("retryable")
        retryable = raw_retry if isinstance(raw_retry, bool) else False
        raw_gap = err.get("capability_gap")
        if code == "CAPABILITY_UNSUPPORTED":
            gap = (
                raw_gap
                if isinstance(raw_gap, str) and raw_gap
                else (f"{raw_method}_unimplemented" if raw_method else "stub_unimplemented")
            )
        else:
            gap = raw_gap if isinstance(raw_gap, str) and raw_gap else None
        message = raw_msg or raw_hint or f"Worker error ({code})."
        hint = raw_hint or "Inspect worker logs for details."
    else:
        code = "INTERNAL_ERROR"
        category = "internal"
        raw_retry = err.get("retryable")
        retryable = raw_retry if isinstance(raw_retry, bool) else False
        gap = None
        if raw_code is None:
            details.setdefault("malformed_error", True)
            if raw_code_val is not None:
                details.setdefault("raw_code_type", type(raw_code_val).__name__)
        else:
            details.setdefault("worker_code", raw_code)
        message = raw_msg or raw_hint or (
            f"Worker error ({raw_code})." if raw_code else "Malformed worker error payload."
        )
        hint = raw_hint or "Inspect worker logs for details."

    if raw_method:
        details.setdefault("method", raw_method)
    if raw_code is not None and raw_code != code:
        details.setdefault("worker_code", raw_code)

    raw_mode = err.get("mode")
    out_mode = raw_mode if isinstance(raw_mode, str) and raw_mode in _VALID_MODES else safe_mode

    raw_audit = err.get("audit_id")
    audit_id = (
        raw_audit
        if isinstance(raw_audit, str) and _AUDIT_ID_RE.match(raw_audit)
        else f"aud_{uuid.uuid4().hex[:16]}"
    )

    out: dict[str, Any] = {
        "code": code,
        "category": category,
        "retryable": retryable,
        "mode": out_mode,
        "capability_gap": gap,
        "message": message,
        "hint": hint,
        "audit_id": audit_id,
    }
    raw_sid = err.get("session_id")
    if raw_sid is None and "session_id" in err:
        out["session_id"] = None
    elif isinstance(raw_sid, str) and _SESSION_ID_RE.match(raw_sid):
        out["session_id"] = raw_sid
    if details:
        out["details"] = details
    return out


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

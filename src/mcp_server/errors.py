"""StructuredError and ErrorEnvelope builders matching spec/tools.schema.json."""

from __future__ import annotations

import uuid
from typing import Any


def new_audit_id() -> str:
    return f"aud_{uuid.uuid4().hex[:16]}"


def make_error_envelope(
    *,
    code: str,
    category: str,
    retryable: bool,
    mode: str,
    capability_gap: str | None,
    message: str,
    hint: str,
    audit_id: str | None = None,
    session_id: str | None = None,
    capability_report: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a canonical ErrorEnvelope (`{ ok: false, error: StructuredError }`)."""
    err: dict[str, Any] = {
        "code": code,
        "category": category,
        "retryable": retryable,
        "mode": mode,
        "capability_gap": capability_gap,
        "message": message,
        "hint": hint,
        "audit_id": audit_id or new_audit_id(),
    }
    if session_id is not None:
        err["session_id"] = session_id
    if capability_report is not None:
        err["capability_report"] = capability_report
    if details is not None:
        err["details"] = details
    return {"ok": False, "error": err}


def unimplemented_tool_error(
    tool_name: str,
    mode: str = "none",
    capability_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Structured error returned by the MCP stub for unimplemented tools."""
    return make_error_envelope(
        code="CAPABILITY_UNSUPPORTED",
        category="capability",
        retryable=False,
        mode=mode,
        capability_gap="stub_unimplemented",
        message=f"Tool '{tool_name}' is not implemented yet in the MCP stdio stub.",
        hint="Implemented against the sample/fixture stub session: install, "
             "launch, tree, act, screenshot, logs, snapshot, reset, assert.",
        capability_report=capability_report,
        details={"stub": True, "tool": tool_name},
    )


def invalid_argument_error(message: str, hint: str, mode: str = "none") -> dict[str, Any]:
    return make_error_envelope(
        code="INVALID_ARGUMENT",
        category="validation",
        retryable=False,
        mode=mode,
        capability_gap=None,
        message=message,
        hint=hint,
    )

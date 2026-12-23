"""Declarative UI and log assertion evaluation over StubRenderSession.

Honesty: evaluates UI tree/package/activity and redacted stub log predicates
in memory. Network assertions (`network_called`, `network_not_called`) fail
with structured `CAPABILITY_UNSUPPORTED` (`capability_gap="network_mock"`).
"""

from __future__ import annotations

import time
from typing import Any

from .logs import LOG_LEVELS
from .screenshot import render_stub_png
from .selector import SelectorError, find_all

_UI_KINDS = (
    "tree_exists",
    "tree_not_exists",
    "text_equals",
    "text_contains",
    "node_state",
    "node_count",
    "activity_is",
    "package_is",
)
_LOG_KINDS = ("log_contains", "log_not_contains")
_NETWORK_KINDS = ("network_called", "network_not_called")
_STATE_KEYS = ("visible", "enabled", "clickable", "editable", "checked", "selected", "focused")
_COUNT_OPS = ("eq", "gte", "lte")


def _validate_int_range(value: Any, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SelectorError(
            "INVALID_ARGUMENT", f"`{name}` must be an integer.",
            f"Pass an integer in [{minimum}, {maximum}].")
    if not minimum <= value <= maximum:
        raise SelectorError(
            "INVALID_ARGUMENT", f"`{name}`={value} out of range [{minimum}, {maximum}].",
            f"Pass a value in [{minimum}, {maximum}].")
    return value


def _require_str(spec: dict[str, Any], field: str, kind: str) -> str:
    val = spec.get(field)
    if not isinstance(val, str):
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"Assertion {kind!r} requires string `{field}`.",
            f"Pass a string `{field}` in AssertionSpec.")
    return val


def _pick_target(matches: list[dict[str, Any]], selector: dict[str, Any]) -> dict[str, Any] | None:
    if "index" in selector:
        idx = selector["index"]
        if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0:
            raise SelectorError(
                "INVALID_ARGUMENT", "Selector `index` must be a non-negative integer.",
                "Pass a 0-based integer index.")
        return matches[idx] if idx < len(matches) else None
    return matches[0] if matches else None


def _eval_one(session: Any, index: int, spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise SelectorError(
            "INVALID_ARGUMENT", f"Assertion at index {index} must be an object.",
            "Pass AssertionSpec objects in `assertions`.")
    kind = spec.get("kind")
    if not isinstance(kind, str):
        raise SelectorError(
            "INVALID_ARGUMENT", f"Assertion at index {index} missing `kind`.",
            "Specify a valid AssertionSpec `kind`.")
    if kind in _NETWORK_KINDS:
        raise SelectorError(
            "CAPABILITY_UNSUPPORTED",
            f"Assertion kind {kind!r} is unsupported in the render fixture stub "
            "(no HTTP/network interception layer).",
            "Use UI or log assertions in fixture mode, or run against emulator/device.",
            capability_gap="network_mock",
        )
    if kind not in _UI_KINDS and kind not in _LOG_KINDS:
        raise SelectorError(
            "INVALID_ARGUMENT", f"Unknown assertion kind {kind!r}.",
            "See AssertionSpec.kind enum in spec/tools.schema.json.")

    spec_id = spec.get("id")
    if spec_id is not None and (not isinstance(spec_id, str) or len(spec_id) > 64):
        raise SelectorError(
            "INVALID_ARGUMENT", "Assertion `id` must be a string <= 64 chars.",
            "Pass a short string id or omit `id`.")

    passed, message, actual = _eval_predicate(session, kind, spec)
    out: dict[str, Any] = {
        "index": index,
        "kind": kind,
        "passed": passed,
        "message": message,
        "actual": actual,
    }
    if spec_id is not None:
        out["id"] = spec_id
    return out


def _eval_predicate(
    session: Any, kind: str, spec: dict[str, Any]
) -> tuple[bool, str, Any]:
    if kind in ("activity_is", "package_is"):
        expected = _require_str(spec, "expected_value", kind)
        actual = session.activity if kind == "activity_is" else session.package_name
        label = "activity" if kind == "activity_is" else "package"
        return actual == expected, f"{label} {actual!r} vs {expected!r}", actual

    if kind in _LOG_KINDS:
        expected = _require_str(spec, "expected_text", kind)
        log_tag = spec.get("log_tag")
        if log_tag is not None and not isinstance(log_tag, str):
            raise SelectorError("INVALID_ARGUMENT", "`log_tag` must be a string.",
                                "Pass a string tag.")
        lvl = spec.get("log_level_min")
        if lvl is not None and (not isinstance(lvl, str) or lvl not in LOG_LEVELS):
            raise SelectorError("INVALID_ARGUMENT", f"Unknown log_level_min {lvl!r}.",
                                "Use verbose|debug|info|warn|error|fatal.")
        queried = session.query_logs(
            level_min=lvl or "verbose",
            tags=[log_tag] if log_tag is not None else None,
            limit=1000,
        )
        hit = any(expected in entry["message"] for entry in queried["entries"])
        passed = hit if kind == "log_contains" else not hit
        return passed, f"log contains {expected!r}: {hit}", hit

    selector = spec.get("selector")
    if not isinstance(selector, dict):
        raise SelectorError(
            "INVALID_ARGUMENT", f"Assertion {kind!r} requires `selector`.",
            "Pass a Selector object.")
    matches = find_all(session.root, selector)

    if kind == "tree_exists":
        return bool(matches), f"{len(matches)} node(s) matched", len(matches)
    if kind == "tree_not_exists":
        return not matches, f"{len(matches)} node(s) matched", len(matches)
    if kind == "node_count":
        want = _validate_int_range(spec.get("expected_count"), "expected_count", 0, 1_000_000)
        op = spec.get("count_op", "eq")
        if op not in _COUNT_OPS:
            raise SelectorError("INVALID_ARGUMENT", f"Unknown count_op {op!r}.",
                                "Use eq|gte|lte.")
        n = len(matches)
        ok = n >= want if op == "gte" else (n <= want if op == "lte" else n == want)
        return ok, f"count {n} {op} {want}", n

    target = _pick_target(matches, selector)
    if kind in ("text_equals", "text_contains"):
        expected = _require_str(spec, "expected_text", kind)
        if target is None:
            return False, "0 nodes matched selector", None
        actual_text = target.get("text")
        if actual_text is None:
            return False, f"node text is null vs {expected!r}", None
        ok = (actual_text == expected) if kind == "text_equals" else (expected in actual_text)
        return ok, f"text {actual_text!r} vs {expected!r}", actual_text

    # node_state
    expected_state = spec.get("expected_state")
    if not isinstance(expected_state, dict) or not expected_state:
        raise SelectorError(
            "INVALID_ARGUMENT",
            "Assertion 'node_state' requires non-empty `expected_state`.",
            "Pass a dict of state booleans.")
    for key, val in expected_state.items():
        if key not in _STATE_KEYS or not isinstance(val, bool):
            raise SelectorError(
                "INVALID_ARGUMENT",
                f"Invalid expected_state entry {key!r}: {val!r}.",
                f"Keys must be in {_STATE_KEYS} with boolean values.")
    if target is None:
        return False, "0 nodes matched selector", None
    state = target.get("state") or {}
    ok = all(state.get(k) is v for k, v in expected_state.items())
    return ok, f"node state check ({'ok' if ok else 'mismatch'})", dict(state)


def evaluate_assertions(session: Any, args: dict[str, Any]) -> dict[str, Any]:
    """Validate AssertInput and evaluate assertions against `session`."""
    started = time.monotonic()
    specs = args.get("assertions")
    if not isinstance(specs, list) or not (1 <= len(specs) <= 32):
        raise SelectorError(
            "INVALID_ARGUMENT", "assert requires 1..32 items in `assertions`.",
            "Pass a non-empty list of AssertionSpec objects.")
    match_mode = args.get("match", "all")
    if match_mode not in ("all", "any"):
        raise SelectorError(
            "INVALID_ARGUMENT", f"Unknown match mode {match_mode!r}.",
            "Use 'all' or 'any'.")
    # Schema defaults (AssertInput): poll until timeout_ms, as spec 5.11
    # promises. timeout_ms=0 means a single evaluation (emulator mode
    # passes 0 and runs its own capture/poll loop around this function).
    timeout_ms = _validate_int_range(
        args.get("timeout_ms", 3000), "timeout_ms", 0, 30000)
    poll_ms = _validate_int_range(
        args.get("poll_interval_ms", 200), "poll_interval_ms", 50, 2000)
    capture_on_failure = args.get("capture_screenshot_on_failure", True)
    if not isinstance(capture_on_failure, bool):
        raise SelectorError(
            "INVALID_ARGUMENT", "`capture_screenshot_on_failure` must be boolean.",
            "Pass true or false.")

    deadline = started + timeout_ms / 1000
    while True:
        # Validation/capability errors raise on the first pass, unretried.
        results = [_eval_one(session, idx, spec) for idx, spec in enumerate(specs)]
        passed = (
            all(r["passed"] for r in results)
            if match_mode == "all"
            else any(r["passed"] for r in results)
        )
        remaining = deadline - time.monotonic()
        if passed or remaining <= 0:
            break
        time.sleep(min(poll_ms / 1000, remaining))
    failure_shot = (
        render_stub_png(session.width, session.height)
        if (not passed and capture_on_failure)
        else None
    )
    duration_ms = max(0, int((time.monotonic() - started) * 1000))
    return {
        "passed": passed,
        "match": match_mode,
        "results": results,
        "duration_ms": duration_ms,
        "rev_id": session.rev_id,
        "failure_screenshot": failure_shot,
    }

"""MCP handlers and strict input validation for logs, assert, network, and env.

Honesty:
- `logs` and UI/log `assert` predicates run honestly over `StubRenderSession`.
- `assert` with `network_called`/`network_not_called` fails with structured
  `CAPABILITY_UNSUPPORTED` (`capability_gap="network_mock"`).
- `network` and `env` validate session & inputs, then fail with structured
  `CAPABILITY_UNSUPPORTED` because the fixture stub has no HTTP proxy/shadow
  or shadow clock/locale/GPS runtime.
"""

from __future__ import annotations

import re
from typing import Any

from render_bridge import SelectorError, StubRenderSession, evaluate_assertions
from render_bridge.logs import parse_rfc3339

_LOGS_KEYS = frozenset({
    "session_id", "cursor", "tail", "limit", "level_min",
    "tags", "package_name", "query", "since_ts",
})
_ASSERT_KEYS = frozenset({
    "session_id", "match", "assertions", "timeout_ms",
    "poll_interval_ms", "capture_screenshot_on_failure",
})
_NETWORK_KEYS = frozenset({
    "session_id", "operation", "rules", "rule_ids", "egress_policy",
    "recorded_cursor", "recorded_limit", "idempotency_key",
})
_ENV_KEYS = frozenset({
    "session_id", "time", "timezone", "locale", "location",
    "clear", "idempotency_key",
})

_NET_OPS = (
    "set_rules", "add_rules", "remove_rules",
    "clear_rules", "list_rules", "get_recorded",
)
_EGRESS_POLICIES = ("deny_unmatched", "allow_passthrough")
_ENV_CLEAR = frozenset({"time", "timezone", "locale", "location", "all"})
_LOCALE_RE = re.compile(r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$")
_IDEMPOTENCY_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,128}$")


def _reject_unknown_keys(
    args: dict[str, Any], allowed: frozenset[str], tool: str
) -> None:
    extra = sorted(set(args) - allowed)
    if extra:
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"Unknown field(s) for `{tool}`: {', '.join(extra)}.",
            f"Check {tool.capitalize()}Input properties in spec/tools.schema.json.",
        )


def _check_idempotency_key(args: dict[str, Any]) -> None:
    if "idempotency_key" not in args:
        return
    key = args["idempotency_key"]
    if not isinstance(key, str) or not _IDEMPOTENCY_RE.match(key):
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"Invalid idempotency_key {key!r}.",
            "Use 1..128 chars matching ^[a-zA-Z0-9._:-]{1,128}$.",
        )


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def handle_logs(
    session: StubRenderSession, args: dict[str, Any], base: dict[str, Any]
) -> dict[str, Any]:
    _reject_unknown_keys(args, _LOGS_KEYS, "logs")
    res = session.query_logs(
        cursor=args.get("cursor"),
        tail=args.get("tail"),
        limit=args.get("limit", 100),
        level_min=args.get("level_min", "info"),
        tags=args.get("tags"),
        package_name=args.get("package_name"),
        query=args.get("query"),
        since_ts=args.get("since_ts"),
    )
    return {**base, "log_source": "jvm_shadow_log", **res}


def handle_assert(
    session: StubRenderSession, args: dict[str, Any], base: dict[str, Any]
) -> dict[str, Any]:
    _reject_unknown_keys(args, _ASSERT_KEYS, "assert")
    res = evaluate_assertions(session, args)
    return {**base, **res}


def handle_network(args: dict[str, Any]) -> None:
    _reject_unknown_keys(args, _NETWORK_KEYS, "network")
    _check_idempotency_key(args)
    op = args.get("operation")
    if not isinstance(op, str) or op not in _NET_OPS:
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"network requires valid `operation` (got {op!r}).",
            f"Use one of: {', '.join(_NET_OPS)}.",
        )
    if op in ("set_rules", "add_rules"):
        rules = args.get("rules")
        if not isinstance(rules, list) or not all(isinstance(r, dict) for r in rules):
            raise SelectorError(
                "INVALID_ARGUMENT",
                f"network operation {op!r} requires `rules` array.",
                "Pass NetworkRule objects in `rules`.",
            )
    if op == "remove_rules":
        rule_ids = args.get("rule_ids")
        if (
            not isinstance(rule_ids, list)
            or not rule_ids
            or not all(isinstance(rid, str) for rid in rule_ids)
        ):
            raise SelectorError(
                "INVALID_ARGUMENT",
                "network operation 'remove_rules' requires non-empty `rule_ids`.",
                "Pass one or more rule IDs to remove.",
            )
    if "egress_policy" in args and args["egress_policy"] not in _EGRESS_POLICIES:
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"Unknown egress_policy {args['egress_policy']!r}.",
            "Use 'deny_unmatched' or 'allow_passthrough'.",
        )
    if "recorded_limit" in args:
        lim = args["recorded_limit"]
        if isinstance(lim, bool) or not isinstance(lim, int) or not 1 <= lim <= 500:
            raise SelectorError(
                "INVALID_ARGUMENT",
                "`recorded_limit` must be an integer in [1, 500].",
                "Pass an integer between 1 and 500.",
            )
    if args.get("recorded_cursor") is not None and not isinstance(
        args["recorded_cursor"], str
    ):
        raise SelectorError(
            "INVALID_ARGUMENT",
            "`recorded_cursor` must be a string or null.",
            "Pass next_recorded_cursor or omit.",
        )

    raise SelectorError(
        "CAPABILITY_UNSUPPORTED",
        f"Tool 'network' (operation {op!r}) is unsupported in the render "
        "fixture stub: no JVM HTTP shadow or proxy interception layer is running.",
        "Run against emulator or device mode once implemented, or wait for "
        "the Robolectric JVM worker HTTP shadow.",
        capability_gap="network_mock",
        operation=op,
        stub=True,
        is_sample_data=True,
    )


def handle_env(args: dict[str, Any]) -> None:
    _reject_unknown_keys(args, _ENV_KEYS, "env")
    _check_idempotency_key(args)

    if "time" in args:
        t = args["time"]
        if not isinstance(t, dict) or "iso8601" not in t:
            raise SelectorError(
                "INVALID_ARGUMENT",
                "`time` must be an object with `iso8601`.",
                "Pass e.g. {'iso8601': '2026-12-14T09:00:00Z', 'freeze': true}.",
            )
        parse_rfc3339(t["iso8601"])
        if "freeze" in t and not isinstance(t["freeze"], bool):
            raise SelectorError(
                "INVALID_ARGUMENT", "`time.freeze` must be a boolean.",
                "Pass true or false.",
            )
    if "timezone" in args:
        tz = args["timezone"]
        if not isinstance(tz, str) or not (1 <= len(tz) <= 64):
            raise SelectorError(
                "INVALID_ARGUMENT",
                "`timezone` must be a non-empty string (<= 64 chars).",
                "Pass an IANA timezone like 'UTC' or 'America/New_York'.",
            )
    if "locale" in args:
        loc = args["locale"]
        if not isinstance(loc, str) or not _LOCALE_RE.match(loc):
            raise SelectorError(
                "INVALID_ARGUMENT",
                f"Invalid BCP-47 `locale` {loc!r}.",
                "Pass a BCP-47 tag like 'en-US' or 'bn-BD'.",
            )
    if "location" in args:
        geo = args["location"]
        if not isinstance(geo, dict):
            raise SelectorError("INVALID_ARGUMENT", "`location` must be an object.",
                                "Pass latitude and longitude.")
        lat, lon = geo.get("latitude"), geo.get("longitude")
        if not _is_num(lat) or not (-90 <= lat <= 90):
            raise SelectorError("INVALID_ARGUMENT",
                                "`location.latitude` must be in [-90, 90].",
                                "Pass a valid latitude.")
        if not _is_num(lon) or not (-180 <= lon <= 180):
            raise SelectorError("INVALID_ARGUMENT",
                                "`location.longitude` must be in [-180, 180].",
                                "Pass a valid longitude.")
        for opt in ("accuracy_m", "speed_mps"):
            if opt in geo and (not _is_num(geo[opt]) or geo[opt] < 0):
                raise SelectorError("INVALID_ARGUMENT",
                                    f"`location.{opt}` must be >= 0.",
                                    f"Pass a non-negative number for `{opt}`.")
        if "altitude_m" in geo and not _is_num(geo["altitude_m"]):
            raise SelectorError("INVALID_ARGUMENT",
                                "`location.altitude_m` must be numeric.",
                                "Pass a number.")
    if "clear" in args:
        clr = args["clear"]
        if (
            not isinstance(clr, list)
            or not all(isinstance(c, str) and c in _ENV_CLEAR for c in clr)
            or len(set(clr)) != len(clr)
        ):
            raise SelectorError(
                "INVALID_ARGUMENT",
                "`clear` must be an array of unique values from "
                "time|timezone|locale|location|all.",
                "Pass unique override names to clear.",
            )

    gap = (
        "time_mock" if "time" in args
        else "location_mock" if "location" in args
        else "locale_mock"
    )
    requested = sorted(
        k for k in args if k not in ("session_id", "idempotency_key")
    )
    raise SelectorError(
        "CAPABILITY_UNSUPPORTED",
        "Tool 'env' is unsupported in the render fixture stub: no JVM shadow "
        "clock, locale resource resolver, or mock GPS provider is running.",
        "Wait for the Robolectric JVM worker (shadow time/locale/location) "
        "or use emulator mode once implemented.",
        capability_gap=gap,
        requested_fields=requested,
        stub=True,
        is_sample_data=True,
    )

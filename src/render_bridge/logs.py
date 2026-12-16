"""Bounded session log buffer, secret redaction, and filtering (contract stub).

Honesty: records fixture seed logs and stub lifecycle/action events in memory.
No Android `logcat` or JVM `ShadowLog` executes here.
"""

from __future__ import annotations

import datetime as _dt
import re
from collections import deque
from typing import Any

from .selector import SelectorError
from .tree import REDACTED_TEXT

LOG_LEVELS = ("verbose", "debug", "info", "warn", "error", "fatal")
_LEVEL_RANK = {level: idx for idx, level in enumerate(LOG_LEVELS)}

_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)
_HEADER_SECRET_RE = re.compile(
    r"((?:Authorization|Proxy-Authorization|Cookie|Set-Cookie|X-API-Key)\s*:\s*)"
    r"(?!\[REDACTED\])([^\r\n]+)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(Bearer\s+)(?!\[REDACTED\])(\S+)", re.IGNORECASE)
_KV_SECRET_RE = re.compile(
    r"((?:token|password|api_key)\s*=\s*)(?!\[REDACTED\])([^\s&\";]+)",
    re.IGNORECASE,
)
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"
)


def utc_now_rfc3339() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_rfc3339(ts: str) -> _dt.datetime:
    if not isinstance(ts, str) or not _RFC3339_RE.match(ts):
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"Invalid RFC 3339 timestamp {ts!r}.",
            "Pass a date-time string like '2026-12-14T16:00:00Z'.",
        )
    normalized = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    try:
        return _dt.datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"Invalid RFC 3339 timestamp {ts!r}: {exc}.",
            "Pass a valid date-time string.",
        ) from exc


def redact_log_message(message: str) -> tuple[str, int]:
    """Redact headers, bearer tokens, passwords, and JWTs; return (clean, count)."""
    count = 0

    def _sub_group1(pattern: re.Pattern[str], text: str) -> str:
        nonlocal count

        def _repl(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return f"{match.group(1)}{REDACTED_TEXT}"

        return pattern.sub(_repl, text)

    out = _sub_group1(_HEADER_SECRET_RE, message)
    out = _sub_group1(_BEARER_RE, out)
    out = _sub_group1(_KV_SECRET_RE, out)

    def _repl_jwt(_: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return REDACTED_TEXT

    out = _JWT_RE.sub(_repl_jwt, out)
    return out, count


def _validate_int_range(
    value: Any, name: str, minimum: int, maximum: int
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"`{name}` must be an integer.",
            f"Pass an integer between {minimum} and {maximum}.",
        )
    if not minimum <= value <= maximum:
        raise SelectorError(
            "INVALID_ARGUMENT",
            f"`{name}`={value} out of range [{minimum}, {maximum}].",
            f"Pass a value between {minimum} and {maximum}.",
        )
    return value


class LogBuffer:
    """Bounded in-memory log ring buffer with cursor, filters, and redaction."""

    def __init__(self, max_entries: int = 1000) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._max_entries = max_entries
        self._entries: deque[dict[str, Any]] = deque()
        self._seq = 0
        self._evicted_through = 0

    def append(
        self,
        level: str,
        tag: str,
        message: str,
        *,
        package_name: str | None = None,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        lvl = level if level in _LEVEL_RANK else "info"
        self._seq += 1
        entry = {
            "seq": self._seq,
            "timestamp": timestamp or utc_now_rfc3339(),
            "level": lvl,
            "tag": str(tag),
            "pid": None,
            "tid": None,
            "package_name": package_name,
            "message": str(message),
        }
        self._entries.append(entry)
        while len(self._entries) > self._max_entries:
            evicted = self._entries.popleft()
            self._evicted_through = evicted["seq"]
        return dict(entry)

    def query(
        self,
        *,
        cursor: str | None = None,
        tail: int | None = None,
        limit: int = 100,
        level_min: str = "info",
        tags: list[str] | None = None,
        package_name: str | None = None,
        query: str | None = None,
        since_ts: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(level_min, str) or level_min not in _LEVEL_RANK:
            raise SelectorError(
                "INVALID_ARGUMENT",
                f"Unknown level_min {level_min!r}.",
                "Use verbose|debug|info|warn|error|fatal.",
            )
        min_rank = _LEVEL_RANK[level_min]

        cursor_seq = 0
        if cursor is not None:
            if not isinstance(cursor, str) or not cursor.isdigit():
                raise SelectorError(
                    "INVALID_ARGUMENT",
                    f"Bad cursor {cursor!r}.",
                    "Pass next_cursor from a previous logs call.",
                )
            cursor_seq = int(cursor)

        limit_val = _validate_int_range(limit, "limit", 1, 1000)
        tail_val = (
            _validate_int_range(tail, "tail", 1, 1000)
            if tail is not None
            else None
        )
        if tags is not None and (
            not isinstance(tags, list) or not all(isinstance(t, str) for t in tags)
        ):
            raise SelectorError(
                "INVALID_ARGUMENT",
                "`tags` must be an array of strings.",
                "Pass e.g. [\"FixtureNotes\"].",
            )
        for fname, val in (("package_name", package_name), ("query", query)):
            if val is not None and not isinstance(val, str):
                raise SelectorError(
                    "INVALID_ARGUMENT",
                    f"`{fname}` must be a string.",
                    f"Pass a string for `{fname}`.",
                )
        since_dt = parse_rfc3339(since_ts) if since_ts is not None else None
        tag_set = set(tags) if tags else None

        dropped_count = max(0, self._evicted_through - cursor_seq)
        redactions = 0
        matched: list[dict[str, Any]] = []
        for raw in self._entries:
            if raw["seq"] <= cursor_seq:
                continue
            if _LEVEL_RANK.get(raw["level"], 2) < min_rank:
                continue
            if tag_set is not None and raw["tag"] not in tag_set:
                continue
            if package_name is not None and raw.get("package_name") != package_name:
                continue
            if since_dt is not None and parse_rfc3339(raw["timestamp"]) < since_dt:
                continue
            clean_msg, n_redacted = redact_log_message(raw["message"])
            redactions += n_redacted
            # Filter query against the redacted message so secrets cannot be probed.
            if query is not None and query not in clean_msg:
                continue
            matched.append({**raw, "message": clean_msg})

        if tail_val is not None:
            matched = matched[-tail_val:]
        has_more = len(matched) > limit_val
        page = matched[:limit_val]
        next_cursor = (
            str(page[-1]["seq"])
            if page
            else str(max(cursor_seq, self._evicted_through))
        )
        return {
            "entries": page,
            "next_cursor": next_cursor,
            "has_more": has_more,
            "dropped_count": dropped_count,
            "redactions_applied": redactions,
        }

"""Parsers for phone-mode adb output (uiautomator/logcat/dumpsys/aapt).

Pure functions over text/bytes so the emulator backend is testable with
a fake adb runner; no Android executes here.
"""

from __future__ import annotations

import datetime as _dt
import re
import struct
import xml.etree.ElementTree as ET
from typing import Any

from render_bridge.tree import REDACTED_TEXT, stable_ref

_ROLE_BY_CLASS = (
    ("EditText", "input"), ("CheckBox", "checkbox"), ("Switch", "switch"),
    ("RadioButton", "radio"), ("ImageButton", "image"),
    ("ImageView", "image"), ("Button", "button"), ("WebView", "webview"),
    ("RecyclerView", "list"), ("ListView", "list"), ("GridView", "list"),
    ("TextView", "text"),
)
_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_LOGCAT_RE = re.compile(
    r"^(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{3})\s+"
    r"(\d+)\s+(\d+)\s+([VDIWEF])\s+(.*?)\s*:\s?(.*)$"
)
_LEVELS = {"V": "verbose", "D": "debug", "I": "info", "W": "warn",
           "E": "error", "F": "fatal"}


def _role(class_name: str) -> str:
    for suffix, role in _ROLE_BY_CLASS:
        if class_name.endswith(suffix):
            return role
    return "container"


def _bool(attrs: dict[str, str], key: str) -> bool:
    return attrs.get(key) == "true"


def _node(elem: ET.Element, path: str, index: int) -> dict[str, Any]:
    attrs = elem.attrib
    class_name = attrs.get("class") or None
    role = _role(class_name or "")
    m = _BOUNDS_RE.search(attrs.get("bounds", ""))
    bounds = ({"left": int(m[1]), "top": int(m[2]),
               "right": int(m[3]), "bottom": int(m[4])} if m else
              {"left": 0, "top": 0, "right": 0, "bottom": 0})
    password = _bool(attrs, "password")
    text = attrs.get("text") or None
    children = [_node(c, f"{path}/{i}", i) for i, c in enumerate(elem)]
    return {
        "ref": stable_ref(role, attrs.get("resource-id") or None,
                          sibling_index=index, path=path),
        "role": role,
        "resource_id": attrs.get("resource-id") or None,
        "text": REDACTED_TEXT if password and text else text,
        "content_desc": attrs.get("content-desc") or None,
        "hint": None,
        "class_name": class_name,
        "bounds": bounds,
        "state": {
            "visible": bounds["right"] > bounds["left"]
                       and bounds["bottom"] > bounds["top"]
                       and attrs.get("displayed", "true") != "false",
            "enabled": _bool(attrs, "enabled"),
            "clickable": _bool(attrs, "clickable"),
            "editable": role == "input" or _bool(attrs, "editable"),
            "scrollable": _bool(attrs, "scrollable"),
            "checked": _bool(attrs, "checked"),
            "selected": _bool(attrs, "selected"),
            "focused": _bool(attrs, "focused"),
            "password": password,
        },
        "children": children,
    }


def parse_uiautomator_xml(text: str) -> tuple[dict[str, Any], str | None]:
    """Return (canonical root node, root package) from a uiautomator dump."""
    start, end = text.find("<?xml"), text.rfind("</hierarchy>")
    if start < 0 or end < 0:
        raise ValueError("no uiautomator XML in dump output")
    hierarchy = ET.fromstring(text[start:end + len("</hierarchy>")])
    kids = list(hierarchy)
    if not kids:
        raise ValueError("uiautomator hierarchy has no nodes")
    package = kids[0].attrib.get("package") or None
    if len(kids) == 1:
        return _node(kids[0], "0", 0), package
    root = _node(kids[0], "0", 0)
    root["role"] = "window"
    root["children"] = [_node(c, f"0/{i}", i) for i, c in enumerate(kids)]
    return root, package


def prune_tree(root: dict[str, Any], *, max_depth: int, max_nodes: int,
               include_invisible: bool) -> tuple[dict[str, Any], int, bool]:
    """Apply depth/node caps; return (root, pruned_count, truncated)."""
    state = {"seen": 0, "pruned": 0, "truncated": False}

    def walk(node: dict[str, Any], depth: int) -> dict[str, Any] | None:
        state["seen"] += 1
        if state["seen"] > max_nodes or depth > max_depth:
            state["pruned"] += 1
            state["truncated"] = True
            return None
        kids = []
        for child in node.get("children") or []:
            if (not include_invisible and not child["state"]["visible"]
                    and not child.get("children")):
                state["pruned"] += 1
                continue
            kept = walk(child, depth + 1)
            if kept is not None:
                kids.append(kept)
        return {**node, "children": kids}

    pruned_root = walk(root, 0)
    assert pruned_root is not None  # max_nodes/depth validated >= 1
    return pruned_root, state["pruned"], state["truncated"]


def parse_logcat(text: str, *, year: int | None = None) -> list[dict[str, Any]]:
    """Parse `logcat -v threadtime` lines into LogEntry-shaped dicts."""
    year = year or _dt.datetime.now(_dt.timezone.utc).year
    entries: list[dict[str, Any]] = []
    for line in text.splitlines():
        m = _LOGCAT_RE.match(line)
        if not m:
            continue
        mon, day, hh, mm, ss, ms, pid, tid, lvl, tag, msg = m.groups()
        entries.append({
            "seq": len(entries) + 1,
            "timestamp": (f"{year:04d}-{mon}-{day}T{hh}:{mm}:{ss}"
                          f".{ms}Z"),
            "level": _LEVELS[lvl],
            "tag": tag.strip() or "logcat",
            "pid": int(pid), "tid": int(tid),
            "package_name": None,
            "message": msg,
        })
    return entries


def parse_aapt_badging(text: str) -> dict[str, Any]:
    """Extract package/version/permissions/native ABIs from aapt badging."""
    out: dict[str, Any] = {"package_name": None, "version_code": 0,
                           "version_name": "unknown", "permissions": [],
                           "native_code": []}
    m = re.search(r"package: name='([^']+)' versionCode='(\d+)' "
                  r"versionName='([^']*)'", text)
    if m:
        out.update(package_name=m[1], version_code=int(m[2]),
                   version_name=m[3] or "unknown")
    out["permissions"] = re.findall(r"uses-permission: name='([^']+)'", text)
    m = re.search(r"native-code:((?: '[^']+')+)", text)
    if m:
        out["native_code"] = re.findall(r"'([^']+)'", m[1])
    return out


def parse_dumpsys_package(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {"version_code": 0, "version_name": "unknown",
                           "granted_permissions": []}
    m = re.search(r"versionCode=(\d+)", text)
    if m:
        out["version_code"] = int(m[1])
    m = re.search(r"versionName=(\S+)", text)
    if m:
        out["version_name"] = m[1]
    block = re.search(r"grantedPermissions:\n((?:\s+[\w.]+\n?)+)", text)
    if block:
        out["granted_permissions"] = block[1].split()
    return out


def parse_top_activity(text: str) -> tuple[str | None, str | None]:
    """(package, activity) from `dumpsys activity activities` output."""
    m = re.search(r"(?:topResumedActivity|mResumedActivity|ResumedActivity)"
                  r"[^\n]*?([\w.]+)/([\w.$]+)", text)
    if not m:
        m = re.search(r"ACTIVITY ([\w.]+)/([\w.$]+)", text)
    return (m[1], m[2]) if m else (None, None)


def parse_devices(text: str) -> dict[str, str]:
    devices: dict[str, str] = {}
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            devices[parts[0]] = parts[1]
    return devices


def parse_snapshot_names(text: str) -> set[str]:
    names: set[str] = set()
    for line in text.splitlines():
        m = re.match(r"\s*(\d+|--)\s+(\S+)\s+", line)
        if m and m[2] not in ("ID", "Tag"):
            names.add(m[2])
    return names


def png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("screencap output is not a PNG")
    width, height = struct.unpack(">II", data[16:24])
    return width, height

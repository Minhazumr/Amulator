"""Token benchmark: Amulator compact/diffed tree vs verbose tree formats.

REPRESENTATIVE, NOT LIVE COMPETITOR MEASUREMENT. The Appium and Maestro
payloads are hand-built renderings of the same fixture screens in the shape
those tools' MCP/hierarchy outputs take (Appium UiAutomator ``pageSource``
XML; Maestro nested-attributes hierarchy JSON), per research/competitive.md.
No Maestro/Appium binary was run. Amulator payloads follow
spec/tools.schema.json TreeOutput/TreeDiff. See docs/TOKEN-BENCHMARK.md.

Usage: python3 benchmarks/token_benchmark.py [--json | --markdown]
Stdlib only. Token counts use tiktoken cl100k_base if installed, else a
documented regex estimator; character/byte counts are exact either way.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any
from xml.sax.saxutils import quoteattr

PKG = "com.example.shop"


def _node(role: str, rid: str | None = None, text: str | None = None,
          desc: str | None = None, cls: str = "android.view.View",
          bounds: tuple[int, int, int, int] = (0, 0, 1080, 2400),
          children: list[dict[str, Any]] | None = None, **state: bool) -> dict[str, Any]:
    base = dict(visible=True, enabled=True, clickable=False, editable=False,
                scrollable=False, checked=False, selected=False, focused=False,
                password=False)
    base.update(state)
    return {"role": role, "resource_id": rid, "text": text, "content_desc": desc,
            "hint": None, "class_name": cls, "bounds": bounds, "state": base,
            "children": children or []}


def _wrap(children: list[dict[str, Any]], depth: int = 2) -> dict[str, Any]:
    """Decorative layout wrappers verbose dumps keep and Amulator prunes."""
    node = _node("container", cls="android.widget.FrameLayout", children=children)
    for _ in range(depth - 1):
        node = _node("container", cls="android.widget.LinearLayout", children=[node])
    return node


def login_screen() -> dict[str, Any]:
    return _node("window", cls="android.widget.FrameLayout", children=[_wrap([
        _node("text", "header_title", "Welcome back", cls="android.widget.TextView",
              bounds=(64, 160, 1016, 260)),
        _node("input", "email_input", "", desc="Email", cls="android.widget.EditText",
              bounds=(64, 340, 1016, 480), clickable=True, editable=True, focused=True),
        _node("input", "password_input", "hunter2-secret", desc="Password",
              cls="android.widget.EditText", bounds=(64, 520, 1016, 660),
              clickable=True, editable=True, password=True),
        _node("button", "login_btn", "Sign in", cls="android.widget.Button",
              bounds=(64, 740, 1016, 880), clickable=True, enabled=False),
        _node("button", "forgot_btn", "Forgot password?", cls="android.widget.Button",
              bounds=(64, 920, 1016, 1020), clickable=True),
        _node("text", "hidden_debug", "debug", cls="android.widget.TextView",
              bounds=(0, 0, 0, 0), visible=False),
    ], depth=3)])


def shop_screen(items: int = 12) -> dict[str, Any]:
    rows = []
    for i in range(items):
        y = 320 + i * 170
        rows.append(_wrap([_node(
            "list_item", f"product_row_{i}", cls="android.view.ViewGroup",
            bounds=(0, y, 1080, y + 160), clickable=True, children=[
                _node("image", f"product_img_{i}", desc=f"Product {i} photo",
                      cls="android.widget.ImageView", bounds=(32, y + 16, 192, y + 144)),
                _node("text", f"product_name_{i}", f"Organic Cotton T-Shirt {i}",
                      cls="android.widget.TextView", bounds=(224, y + 24, 760, y + 84)),
                _node("text", f"product_price_{i}", f"BDT {499 + i * 50}",
                      cls="android.widget.TextView", bounds=(224, y + 92, 520, y + 144)),
                _node("button", f"add_btn_{i}", "Add", cls="android.widget.Button",
                      bounds=(800, y + 40, 1048, y + 128), clickable=True),
            ])], depth=2))
    return _node("window", cls="android.widget.FrameLayout", children=[_wrap([
        _node("text", "shop_title", "Shop", cls="android.widget.TextView",
              bounds=(64, 80, 500, 200)),
        _node("input", "search_input", "", desc="Search products",
              cls="android.widget.EditText", bounds=(64, 210, 1016, 300),
              clickable=True, editable=True),
        _node("list", "product_list", cls="androidx.recyclerview.widget.RecyclerView",
              bounds=(0, 320, 1080, 2400), scrollable=True, children=rows),
    ], depth=2)])


def settings_screen(rows_n: int = 24) -> dict[str, Any]:
    rows = []
    for i in range(rows_n):
        y = 240 + i * 150
        rows.append(_wrap([_node(
            "list_item", f"setting_row_{i}", cls="android.view.ViewGroup",
            bounds=(0, y, 1080, y + 140), clickable=True, children=[
                _node("text", f"setting_label_{i}", f"Setting option number {i}",
                      cls="android.widget.TextView", bounds=(64, y + 20, 700, y + 80)),
                _node("text", f"setting_value_{i}", "Enabled" if i % 3 else "Disabled",
                      cls="android.widget.TextView", bounds=(64, y + 84, 700, y + 128)),
                _node("switch", f"setting_switch_{i}", desc=f"Toggle setting {i}",
                      cls="android.widget.Switch", bounds=(880, y + 32, 1016, y + 108),
                      clickable=True, checked=bool(i % 3)),
            ])], depth=2))
    return _node("window", cls="android.widget.FrameLayout", children=[_wrap([
        _node("text", "settings_title", "Settings", cls="android.widget.TextView",
              bounds=(64, 80, 600, 200)),
        _node("list", "settings_list", cls="androidx.recyclerview.widget.RecyclerView",
              bounds=(0, 240, 1080, 2400), scrollable=True, children=rows),
    ], depth=2)])


SCREENS = {"login": login_screen, "shop_list": shop_screen, "settings": settings_screen}


def count_nodes(node: dict[str, Any]) -> int:
    return 1 + sum(count_nodes(c) for c in node["children"])


# --- Amulator renderings (spec TreeOutput / TreeDiff, compact JSON) ---

def _prune(node: dict[str, Any], counter: list[int], stats: dict[str, int]) -> list[dict[str, Any]]:
    left, top, right, bottom = node["bounds"]
    if not node["state"]["visible"] or right <= left or bottom <= top:
        stats["pruned"] += 1
        return []
    children: list[dict[str, Any]] = []
    for child in node["children"]:
        children.extend(_prune(child, counter, stats))
    decorative = (node["role"] == "container" and not node["resource_id"]
                  and not node["text"] and not node["content_desc"]
                  and not any(node["state"][k] for k in
                              ("clickable", "editable", "scrollable", "checked",
                               "selected", "focused", "password")))
    if decorative:
        stats["pruned"] += 1
        return children
    counter[0] += 1
    text = "[REDACTED]" if node["state"]["password"] else node["text"]
    return [{
        "ref": f"n_{counter[0]:06x}", "role": node["role"],
        "resource_id": (f"{PKG}:id/{node['resource_id']}" if node["resource_id"] else None),
        "text": text, "content_desc": node["content_desc"], "hint": node["hint"],
        "class_name": node["class_name"],
        "bounds": {"left": left, "top": top, "right": right, "bottom": bottom},
        "state": dict(node["state"]), "children": children,
    }]


def _envelope(root: Any, diff: Any, pruned: int, fmt: str) -> str:
    payload = {
        "audit_id": "aud_01JF0AA10002", "session_id": "ses_01JF0A9K1XYZ",
        "mode": "emulator", "tree_source": "accessibility_uiautomator",
        "rev_id": 4, "base_rev_id": 3 if fmt == "diff" else None,
        "format_returned": fmt, "fallback_reason": None, "root_package": PKG,
        "root_activity": ".MainActivity", "captured_at": "2026-12-14T16:01:12Z",
        "pruned_node_count": pruned, "truncated": False, "root": root, "diff": diff,
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def amulator_full(screen: dict[str, Any]) -> str:
    stats = {"pruned": 0}
    root = _prune(screen, [0], stats)[0]
    return _envelope(root, None, stats["pruned"], "full")


def amulator_diff(screen: dict[str, Any]) -> str:
    """One step's change: 2 changed nodes + 1 added, rest unchanged.

    Derived from the pruned full tree so refs/fields match the full format.
    """
    stats = {"pruned": 0}
    root = _prune(screen, [0], stats)[0]
    flat: list[dict[str, Any]] = []

    def collect(n: dict[str, Any]) -> None:
        flat.append(n)
        for c in n["children"]:
            collect(c)

    collect(root)
    changed_src = [n for n in flat if n["role"] in ("button", "switch", "text")][:2]
    changed = []
    for src in changed_src:
        node = {k: v for k, v in src.items() if k != "children"}
        node["state"] = {**src["state"], "enabled": True}
        changed.append({"ref": src["ref"], "changed_fields": ["state.enabled"], "node": node})
    added_node = {k: v for k, v in flat[-1].items() if k != "children"}
    added_node = {**added_node, "ref": "n_00ffee", "text": "Saved"}
    diff = {"screen_changed": False,
            "added": [{"parent_ref": root["ref"], "node": added_node}],
            "removed": [], "changed": changed,
            "unchanged_count": len(flat) - len(changed)}
    return _envelope(None, diff, stats["pruned"], "diff")


# --- Representative verbose renderings (NOT live competitor captures) ---

def _bool(v: bool) -> str:
    return "true" if v else "false"


def appium_xml(screen: dict[str, Any], pretty: bool = True) -> str:
    """Representative UiAutomator pageSource XML (Appium MCP hierarchy shape)."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<hierarchy rotation=\"0\">"]

    def emit(node: dict[str, Any], index: int, depth: int) -> None:
        s, (l, t, r, b) = node["state"], node["bounds"]
        attrs = {
            "index": str(index), "text": node["text"] or "",
            "resource-id": f"{PKG}:id/{node['resource_id']}" if node["resource_id"] else "",
            "class": node["class_name"], "package": PKG,
            "content-desc": node["content_desc"] or "",
            "checkable": _bool(node["role"] in ("checkbox", "switch")),
            "checked": _bool(s["checked"]), "clickable": _bool(s["clickable"]),
            "enabled": _bool(s["enabled"]), "focusable": _bool(s["clickable"] or s["editable"]),
            "focused": _bool(s["focused"]), "scrollable": _bool(s["scrollable"]),
            "long-clickable": "false", "password": _bool(s["password"]),
            "selected": _bool(s["selected"]), "bounds": f"[{l},{t}][{r},{b}]",
            "displayed": _bool(s["visible"]),
        }
        attr_s = " ".join(f"{k}={quoteattr(v)}" for k, v in attrs.items())
        indent = "  " * depth if pretty else ""
        if node["children"]:
            lines.append(f"{indent}<node {attr_s}>")
            for i, child in enumerate(node["children"]):
                emit(child, i, depth + 1)
            lines.append(f"{indent}</node>")
        else:
            lines.append(f"{indent}<node {attr_s} />")

    emit(screen, 0, 1)
    lines.append("</hierarchy>")
    return "\n".join(lines) if pretty else "".join(lines)


def maestro_json(screen: dict[str, Any], pretty: bool = True) -> str:
    """Representative Maestro hierarchy JSON (nested attributes + children)."""
    def convert(node: dict[str, Any]) -> dict[str, Any]:
        s, (l, t, r, b) = node["state"], node["bounds"]
        return {
            "attributes": {
                "accessibilityText": node["content_desc"] or "",
                "text": node["text"] or "",
                "resource-id": f"{PKG}:id/{node['resource_id']}" if node["resource_id"] else "",
                "class": node["class_name"],
                "bounds": {"x": l, "y": t, "width": r - l, "height": b - t},
                "enabled": s["enabled"], "visible": s["visible"],
                "focused": s["focused"], "selected": s["selected"],
                "checked": s["checked"], "clickable": s["clickable"],
            },
            "children": [convert(c) for c in node["children"]],
        }

    tree = convert(screen)
    return json.dumps(tree, indent=2) if pretty else json.dumps(tree, separators=(",", ":"))


FORMATS = {
    "amulator_diff": amulator_diff,
    "amulator_full": amulator_full,
    "appium_xml_representative_minified": lambda s: appium_xml(s, pretty=False),
    "appium_xml_representative_pretty": lambda s: appium_xml(s, pretty=True),
    "maestro_json_representative_minified": lambda s: maestro_json(s, pretty=False),
    "maestro_json_representative_pretty": lambda s: maestro_json(s, pretty=True),
}

_TOKEN_RE = re.compile(r"[A-Za-z]+|[0-9]+|[^\sA-Za-z0-9]+")


def _estimate_tokens(text: str) -> int:
    """Uncalibrated BPE-like estimate: letter runs ~5 chars/token, digit
    runs ~3, punctuation runs ~2 (BPE merges pairs like '","'), whitespace
    free (merged into neighbours). For relative comparison only; absolute
    values are not a real tokenizer's counts. Chars/bytes are exact."""
    total = 0
    for match in _TOKEN_RE.finditer(text):
        piece = match.group()
        width = 5 if piece[0].isalpha() else 3 if piece[0].isdigit() else 2
        total += -(-len(piece) // width)
    return total


def count_tokens(text: str) -> tuple[int, str]:
    """Exact tiktoken count if available, else regex estimate (labelled)."""
    try:
        import tiktoken  # type: ignore[import-not-found]
        return len(tiktoken.get_encoding("cl100k_base").encode(text)), "tiktoken:cl100k_base"
    except Exception:
        return _estimate_tokens(text), "regex-estimate-uncalibrated"


def run_benchmark() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    method = ""
    for screen_name, build in SCREENS.items():
        screen = build()
        for fmt_name, render in FORMATS.items():
            payload = render(screen)
            tokens, method = count_tokens(payload)
            rows.append({
                "screen": screen_name, "source_nodes": count_nodes(screen),
                "format": fmt_name, "chars": len(payload),
                "bytes": len(payload.encode("utf-8")), "tokens": tokens,
            })
    return {"token_method": method, "representative_competitors": True, "rows": rows}


def to_markdown(result: dict[str, Any]) -> str:
    lines = [f"Token method: `{result['token_method']}` "
             "(competitor formats representative, not live captures).", "",
             "| Screen (source nodes) | Format | Chars | Tokens | vs Amulator full |",
             "| --- | --- | ---: | ---: | ---: |"]
    by_screen: dict[str, list[dict[str, Any]]] = {}
    for row in result["rows"]:
        by_screen.setdefault(row["screen"], []).append(row)
    for screen, rows in by_screen.items():
        base = next(r["tokens"] for r in rows if r["format"] == "amulator_full")
        for r in rows:
            lines.append(f"| {screen} ({r['source_nodes']}) | {r['format']} | "
                         f"{r['chars']} | {r['tokens']} | {r['tokens'] / base:.2f}x |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--json", action="store_true")
    group.add_argument("--markdown", action="store_true")
    args = parser.parse_args(argv)
    result = run_benchmark()
    if args.json:
        print(json.dumps(result, indent=2))
    elif args.markdown:
        print(to_markdown(result))
    else:
        for r in result["rows"]:
            print(f"{r['screen']:10s} {r['format']:42s} chars={r['chars']:6d} "
                  f"tokens={r['tokens']:6d} ({result['token_method']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

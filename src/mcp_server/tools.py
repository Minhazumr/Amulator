"""Exact 11-tool registry loaded from spec/tools.schema.json."""

from __future__ import annotations

import json
import pathlib
from typing import Any


TOOL_NAMES: tuple[str, ...] = (
    "install",
    "launch",
    "tree",
    "act",
    "screenshot",
    "logs",
    "network",
    "env",
    "snapshot",
    "reset",
    "assert",
)

_DEFAULT_SCHEMA_PATH = pathlib.Path(__file__).resolve().parents[2] / "spec" / "tools.schema.json"


def _load_schema(schema_path: pathlib.Path = _DEFAULT_SCHEMA_PATH) -> dict[str, Any]:
    with open(schema_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def list_mcp_tools(schema_path: pathlib.Path = _DEFAULT_SCHEMA_PATH) -> list[dict[str, Any]]:
    """Return the exact 11 MCP tool definitions with inputSchema from spec/tools.schema.json."""
    spec = _load_schema(schema_path)
    defs = spec.get("$defs", {})
    spec_names = tuple(defs.get("ToolName", {}).get("enum", []))
    if spec_names != TOOL_NAMES:
        raise RuntimeError(f"Spec ToolName mismatch: expected {TOOL_NAMES}, got {spec_names}")

    tools: list[dict[str, Any]] = []
    for name in TOOL_NAMES:
        input_key = f"{name.capitalize()}Input"
        input_def = defs[input_key]
        input_schema: dict[str, Any] = {
            "$schema": spec.get("$schema", "https://json-schema.org/draft/2020-12/schema"),
            "type": "object",
            "properties": input_def.get("properties", {}),
            "required": input_def.get("required", []),
            "additionalProperties": input_def.get("additionalProperties", False),
            "$defs": defs,
        }
        if "allOf" in input_def:
            input_schema["allOf"] = input_def["allOf"]
        tools.append(
            {
                "name": name,
                "description": input_def.get("description", f"Amulator '{name}' tool (stub)."),
                "inputSchema": input_schema,
            }
        )
    return tools

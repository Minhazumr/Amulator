"""Minimal JSON Schema (Draft 2020-12 subset) validator, stdlib only.

Supports exactly the keywords used by spec/tools.schema.json: local $ref,
type (incl. lists), enum, const, required, properties, additionalProperties
(bool or schema), items, pattern, min/maxLength, minimum/maximum,
min/maxItems, uniqueItems, minProperties, allOf, oneOf, if/then, and
format: date-time (light RFC 3339 shape check). Unknown keywords raise, so
a spec change cannot silently pass unvalidated. Not a general validator.
"""

from __future__ import annotations

import re
from typing import Any

_SUPPORTED = {
    "$ref", "$defs", "$schema", "$id", "title", "description", "default",
    "type", "enum", "const", "required", "properties",
    "additionalProperties", "items", "pattern", "minLength", "maxLength",
    "minimum", "maximum", "minItems", "maxItems", "uniqueItems",
    "minProperties", "allOf", "oneOf", "if", "then", "format",
}
_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "null": type(None),
}
_DT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


def _is_type(value: Any, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def validate(instance: Any, schema: dict[str, Any], root: dict[str, Any],
             path: str = "$") -> list[str]:
    """Return a list of violation strings; empty means valid."""
    unknown = set(schema) - _SUPPORTED
    if unknown:
        raise ValueError(f"unsupported schema keyword(s) at {path}: {sorted(unknown)}")
    errors: list[str] = []

    if "$ref" in schema:
        ref = schema["$ref"]
        prefix = "#/$defs/"
        if not ref.startswith(prefix) or ref[len(prefix):] not in root.get("$defs", {}):
            return [f"{path}: unresolvable $ref {ref!r}"]
        errors += validate(instance, root["$defs"][ref[len(prefix):]], root, path)
        rest = {k: v for k, v in schema.items() if k != "$ref"}
        if rest:
            errors += validate(instance, rest, root, path)
        return errors

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: {instance!r} != const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in enum {schema['enum']}")
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(instance, n) for n in names):
            errors.append(f"{path}: {type(instance).__name__} is not {names}")
            return errors  # further checks would be noise

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing required {key!r}")
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            errors.append(f"{path}: fewer than {schema['minProperties']} properties")
        props = schema.get("properties", {})
        addl = schema.get("additionalProperties", True)
        for key, val in instance.items():
            if key in props:
                errors += validate(val, props[key], root, f"{path}.{key}")
            elif addl is False:
                errors.append(f"{path}: additional property {key!r} not allowed")
            elif isinstance(addl, dict):
                errors += validate(val, addl, root, f"{path}.{key}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if schema.get("uniqueItems") and len({repr(i) for i in instance}) != len(instance):
            errors.append(f"{path}: items are not unique")
        if "items" in schema:
            for i, item in enumerate(instance):
                errors += validate(item, schema["items"], root, f"{path}[{i}]")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: {instance!r} does not match {schema['pattern']!r}")
        if schema.get("format") == "date-time" and not _DT.match(instance):
            errors.append(f"{path}: {instance!r} is not an RFC 3339 date-time")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} > maximum {schema['maximum']}")

    for sub in schema.get("allOf", []):
        errors += validate(instance, sub, root, path)
    if "oneOf" in schema:
        ok = sum(1 for sub in schema["oneOf"] if not validate(instance, sub, root, path))
        if ok != 1:
            errors.append(f"{path}: matches {ok} oneOf branches, expected exactly 1")
    if "if" in schema and not validate(instance, schema["if"], root, path):
        if "then" in schema:
            errors += validate(instance, schema["then"], root, path)
    return errors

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
        if "pattern" in schema:
            pat = schema["pattern"]
            pat = f"{pat[:-1]}\\Z" if pat.endswith("$") and not pat.endswith("\\$") else pat
            if not re.search(pat, instance):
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


def validate_structured_error(err: Any, root: dict[str, Any], path: str = "$.error") -> list[str]:
    """Validate StructuredError schema plus capability_gap null-vs-string parity rule."""
    errors = validate(err, root["$defs"]["StructuredError"], root, path)
    if isinstance(err, dict):
        code, cat, gap = err.get("code"), err.get("category"), err.get("capability_gap")
        if code == "CAPABILITY_UNSUPPORTED":
            if not isinstance(gap, str) or not gap.strip():
                errors.append(f"{path}.capability_gap: CAPABILITY_UNSUPPORTED requires non-empty string, got {gap!r}")
        elif isinstance(cat, str) and cat != "capability" and gap is not None:
            errors.append(f"{path}.capability_gap: non-capability error ({cat}) requires null, got {gap!r}")
    return errors


def validate_error_envelope(envelope: Any, root: dict[str, Any]) -> list[str]:
    """Validate ErrorEnvelope schema plus StructuredError capability_gap rule."""
    errors = validate(envelope, root["$defs"]["ErrorEnvelope"], root, "$")
    if isinstance(envelope, dict) and "error" in envelope:
        # Append only semantic capability_gap violations not already reported by schema.
        schema_errs = set(validate(envelope["error"], root["$defs"]["StructuredError"], root, "$.error"))
        for msg in validate_structured_error(envelope["error"], root, "$.error"):
            if msg not in schema_errs:
                errors.append(msg)
    return errors


def validate_mcp_envelope(envelope: Any, root: dict[str, Any]) -> list[str]:
    """Validate either ErrorEnvelope (ok=false) or ToolOutputEnvelope (ok=true)."""
    if isinstance(envelope, dict) and envelope.get("ok") is False:
        return validate_error_envelope(envelope, root)
    return validate(envelope, root["$defs"]["ToolOutputEnvelope"], root, "$")


_FORBIDDEN_OUTPUT_KEYS = frozenset({"stub", "is_sample_data", "sample"})
_FORBIDDEN_ERROR_SAMPLE_KEYS = frozenset({"is_sample_data", "sample"})


def _find_forbidden_keys(obj: Any, forbidden: frozenset[str], path: str) -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for key, val in obj.items():
            if isinstance(key, str) and key.lower() in forbidden:
                hits.append(f"{path}: forbidden key {key!r}")
            hits.extend(_find_forbidden_keys(val, forbidden, f"{path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_forbidden_keys(item, forbidden, f"{path}[{idx}]"))
    return hits


def validate_call_tool_meta_honesty(result: Any) -> list[str]:
    """Check CallToolResult._meta honesty and no stub/sample leakage into output/errors."""
    if not isinstance(result, dict):
        return ["$: CallToolResult must be a dict"]
    errors: list[str] = []
    is_error = result.get("isError")
    if not isinstance(is_error, bool):
        errors.append(f"$.isError: expected bool, got {is_error!r}")
    meta = result.get("_meta")
    if not isinstance(meta, dict):
        errors.append(f"$._meta: expected dict, got {type(meta).__name__}")
        meta = {}
    sc = result.get("structuredContent")
    if not isinstance(sc, dict):
        errors.append(f"$.structuredContent: expected dict, got {type(sc).__name__}")
        return errors

    if is_error is False:
        if sc.get("ok") is not True:
            errors.append(f"$.structuredContent.ok: expected True when isError=False, got {sc.get('ok')!r}")
        for flag in ("stub", "is_sample_data"):
            if meta.get(flag) is not True:
                errors.append(f"$._meta.{flag}: success stub result requires True, got {meta.get(flag)!r}")
        errors.extend(_find_forbidden_keys(sc, _FORBIDDEN_OUTPUT_KEYS, "$.structuredContent"))
        return errors

    if is_error is True:
        if sc.get("ok") is not False or not isinstance(sc.get("error"), dict):
            errors.append("$.structuredContent: error result requires ok=False and error object")
            return errors
        if meta.get("stub") is not True:
            errors.append(f"$._meta.stub: stub server error requires True, got {meta.get('stub')!r}")
        if meta.get("is_sample_data") is not False:
            errors.append(f"$._meta.is_sample_data: error result must be False, got {meta.get('is_sample_data')!r}")
        if "sample" in meta:
            errors.append("$._meta.sample: forbidden sample claim on error result")
        err = sc["error"]
        errors.extend(_find_forbidden_keys(err, _FORBIDDEN_ERROR_SAMPLE_KEYS, "$.structuredContent.error"))
        for hit in _find_forbidden_keys(err, frozenset({"stub"}), "$.structuredContent.error"):
            is_cap_details = (
                hit == "$.structuredContent.error.details: forbidden key 'stub'"
                and err.get("code") == "CAPABILITY_UNSUPPORTED"
                and isinstance(err.get("details"), dict)
                and err["details"].get("stub") is True
            )
            if not is_cap_details:
                errors.append(hit)
    return errors

"""Schema-driven result validation — inlined from spec/result_validator.py.

v0.8.0: this is the validate module's own copy. It imports only from
``pipeflow_mcp.errors`` (``StageResultInvalid``) and stdlib + jsonschema.
The core's ``spec/result_validator.py`` is retained as the no-module
fallback (and for ``validate_payload`` / ``check_schema_sanity`` which
are not needed by the validate module hook).

Resource bounds (defense-in-depth against malformed agent payloads):
- ``RESULT_MAX_BYTES = 64 * 1024`` — UTF-8 byte size cap
- ``RESULT_MAX_DEPTH = 16`` — nested dict/list depth cap
- ``RESULT_SCHEMA_MAX_DEPTH = 8`` — schema depth cap (not used here)
"""

from __future__ import annotations

import json
import re
from typing import Any

import jsonschema
from jsonschema import Draft202012Validator

from pipeflow_mcp.errors import StageResultInvalid

__all__ = [
    "validate_result",
    "RESULT_MAX_BYTES",
    "RESULT_MAX_DEPTH",
    "RESULT_SCHEMA_MAX_DEPTH",
]

# ---------------------------------------------------------------------------
# Resource bounds
# ---------------------------------------------------------------------------

RESULT_MAX_BYTES: int = 64 * 1024
RESULT_MAX_DEPTH: int = 16
RESULT_SCHEMA_MAX_DEPTH: int = 8

# ---------------------------------------------------------------------------
# Internal exception
# ---------------------------------------------------------------------------


class _SchemaShapeInvalid(Exception):
    """Internal: shape or sanity violation. Translated by callers to
    ``StageResultInvalid``. Not exported."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def validate_result(
    stage_id: str,
    schema: dict[str, Any],
    result: dict[str, Any],
) -> None:
    """Validate `result` against `schema` with depth + size + shape checks.

    Order (cheap → expensive, allocation-free → allocation-heavy):
    1. **Depth** pre-check (iterative, early-exits at the bound).
    2. **Size** pre-check (JSON-serialized UTF-8 byte count).
    3. **Shape** check via ``jsonschema.iter_errors`` (collects all errors).

    Raises ``StageResultInvalid(stage_id, errors, size_bytes=, depth=)`` on
    any failure.
    """
    # 1. Depth pre-check.
    depth = _dict_depth(result, RESULT_MAX_DEPTH)
    if depth > RESULT_MAX_DEPTH:
        raise StageResultInvalid(
            stage_id=stage_id,
            errors=[f"result depth {depth} exceeds limit {RESULT_MAX_DEPTH}"],
            depth=depth,
        )

    # 2. Size pre-check.
    try:
        size = len(json.dumps(result).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise StageResultInvalid(
            stage_id=stage_id,
            errors=[f"result not JSON-serializable: {exc}"],
            depth=depth,
        ) from exc
    except RecursionError as exc:
        raise StageResultInvalid(
            stage_id=stage_id,
            errors=[f"result nesting too deep ({type(exc).__name__})"],
            depth=depth,
        ) from exc
    if size > RESULT_MAX_BYTES:
        raise StageResultInvalid(
            stage_id=stage_id,
            errors=[f"result size {size} bytes exceeds limit {RESULT_MAX_BYTES}"],
            size_bytes=size,
            depth=depth,
        )

    # 3. Shape check.
    try:
        validate_shape(schema, result)
    except _SchemaShapeInvalid as exc:
        raise StageResultInvalid(
            stage_id=stage_id,
            errors=exc.errors,
            size_bytes=size,
            depth=depth,
        ) from exc


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def validate_shape(schema: dict[str, Any], payload: dict[str, Any]) -> None:
    """Validate `payload` against `schema` and raise ``_SchemaShapeInvalid``.

    All errors are collected via ``iter_errors`` (not fail-fast).
    """
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if not errors:
        return
    messages = [_format_error(e) for e in errors]
    raise _SchemaShapeInvalid(messages)


_QUOTED_VALUE = re.compile(r"'[^']*'")


def _format_error(error: jsonschema.ValidationError) -> str:
    """Render a single ``ValidationError`` to a stable, agent-friendly string.

    Never includes the raw instance value, absolute paths, or any fragment
    that could leak payload content.
    """
    path = "/".join(str(p) for p in error.absolute_path) or "<root>"
    validator = error.validator
    desc_map = {
        "type": "value type does not match schema",
        "additionalProperties": "unexpected additional property",
        "unevaluatedProperties": "unexpected unevaluated property",
        "oneOf": "value does not match any oneOf branch",
        "anyOf": "value does not match any anyOf branch",
        "allOf": "value does not satisfy all allOf branches",
        "not": "value must not match not schema",
        "const": "value not equal to const",
        "enum": "value not in allowed enum",
        "minimum": "value below minimum",
        "maximum": "value above maximum",
        "exclusiveMinimum": "value below exclusive minimum",
        "exclusiveMaximum": "value above exclusive maximum",
        "multipleOf": "value not a multiple of multipleOf",
        "minLength": "string shorter than minLength",
        "maxLength": "string longer than maxLength",
        "pattern": "string does not match pattern",
        "format": "string does not match format",
        "minItems": "array shorter than minItems",
        "maxItems": "array longer than maxItems",
        "uniqueItems": "array items are not unique",
        "contains": "array does not contain required item",
        "minContains": "array contains fewer than minContains items",
        "maxContains": "array contains more than maxContains items",
        "minProperties": "object has fewer than minProperties keys",
        "maxProperties": "object has more than maxProperties keys",
        "patternProperties": "object property does not match patternProperties",
        "propertyNames": "object property name does not match propertyNames",
        "dependencies": "object dependency not satisfied",
        "dependentRequired": "object dependent required field missing",
        "dependentSchemas": "object dependent schema not satisfied",
        "if": "if condition failed",
    }
    desc = desc_map.get(str(validator))
    if desc is not None:
        return f"{path}: {desc}"
    if validator == "required":
        missing = getattr(error, "message", "")
        return f"{path}: {missing}"
    sanitized = _QUOTED_VALUE.sub("'<value>'", error.message)
    return f"{path}: {sanitized}"


def _dict_depth(obj: Any, limit: int) -> int:
    """Iterative max nesting depth of dict/list structures, bounded by `limit`.

    Returns ``min(actual_depth, limit + 1)`` so the caller can compare
    against ``limit``. Early-exits when the limit is exceeded.

    Cycle-safe: tracks ``id()`` of dict/list containers already on the
    stack to avoid infinite recursion on cyclic refs.
    """
    max_depth = 0
    seen: set[int] = set()
    stack: list[tuple[Any, int]] = [(obj, 1)]
    while stack:
        node, d = stack.pop()
        if isinstance(node, (dict, list)):
            if d > max_depth:
                max_depth = d
                if max_depth > limit:
                    return max_depth
            if id(node) in seen:
                continue
            seen.add(id(node))
            for v in node.values() if isinstance(node, dict) else node:
                stack.append((v, d + 1))
    return max_depth

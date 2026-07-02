"""Schema-driven payload validation (B2 §1.6 + spec `pipeline-dashboard`).

Public API:
- `validate_payload(report_type, payload)` — report payload shape check
  (raises `ReportSchemaValidationError`, v3.2 §6.12).
- `check_schema_sanity(schema)` — verifies a `result_schema` dict is
  itself a valid JSON Schema (no self-reference, depth bounded).
  Raises `_SchemaShapeInvalid` (private) on failure; callers translate.

v1.0.0: ``validate_result`` removed — result validation lives in the
validate module.

Resource bounds (defense-in-depth against malformed agent payloads):
- `RESULT_MAX_BYTES = 64 * 1024` — UTF-8 byte size cap on the JSON
  serialization of a stage result (measured in bytes, not chars, so
  non-ASCII content can't blow past the cap).
- `RESULT_MAX_DEPTH = 16` — nested dict/list depth cap
- `RESULT_SCHEMA_MAX_DEPTH = 8` — schema is typically simpler

All errors are collected via `jsonschema.iter_errors` and reported in a
single round-trip so the agent sees the full picture per spec
§"Schema validation collects all errors".

This module is **pure** (zero DAO, zero business imports beyond the
re-exported errors).
"""

from __future__ import annotations

import re
from typing import Any

import jsonschema
from jsonschema import Draft202012Validator

from pipeflow_mcp.errors import ReportSchemaValidationError
from pipeflow_mcp.spec.report_registry import get_schema

__all__ = [
    "validate_payload",
    "check_schema_sanity",
    "RESULT_MAX_BYTES",
    "RESULT_MAX_DEPTH",
    "RESULT_SCHEMA_MAX_DEPTH",
]


# ---------------------------------------------------------------------------
# Resource bounds
# ---------------------------------------------------------------------------

RESULT_MAX_BYTES: int = 64 * 1024
"""Maximum UTF-8 byte size of the JSON serialization of a stage result."""

RESULT_MAX_DEPTH: int = 16
"""Maximum nested dict/list depth of a stage result."""

RESULT_SCHEMA_MAX_DEPTH: int = 8
"""Maximum nested dict/list depth of a result_schema (typically simpler)."""


# ---------------------------------------------------------------------------
# Internal exception
# ---------------------------------------------------------------------------


class _SchemaShapeInvalid(Exception):
    """Internal: shape or sanity violation. Translated by callers to
    domain-specific errors (`ReportSchemaValidationError` or
    `StageResultInvalid`). Not exported."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def validate_payload(report_type: str, payload: dict[str, Any]) -> None:
    """Validate `payload` against the registered schema for `report_type`.

    Raises `ReportSchemaValidationError` listing all validation errors
    joined by `; `. Returns `None` on success.
    """
    schema = get_schema(report_type)
    try:
        validate_shape(schema, payload)
    except _SchemaShapeInvalid as exc:
        raise ReportSchemaValidationError(report_type=report_type, errors=exc.errors) from exc


def check_schema_sanity(schema: dict[str, Any]) -> None:
    """Verify `schema` is a valid JSON Schema usable as `result_schema`.

    Raises `_SchemaShapeInvalid` (private; callers translate to
    `CreateInputInvalid` / `AppendInputInvalid`) listing ALL problems
    found (meta-validation + depth + RecursionError). All checks run
    even when an earlier one fails, so the agent sees the complete
    picture.

    Note on self-referential `$ref`: jsonschema Draft 2020-12 allows
    recursive schema definitions (e.g. tree structures). The library
    applies its own recursion limit at validation time, so a syntactically
    valid self-referential schema is accepted here. Runtime cost is
    bounded by jsonschema's max-depth guard.
    """
    errors: list[str] = []

    # 1. Draft 2020-12 schema meta-validation. Catch RecursionError
    #    separately so a pathologically deep schema (depth > sys limit)
    #    surfaces as a clear schema error instead of crashing.
    try:
        Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError as exc:
        errors.append(f"schema: {exc.message}")
    except RecursionError as exc:
        errors.append(f"schema: nesting too deep ({type(exc).__name__})")

    # 2. Nested depth bound (defense-in-depth). `_dict_depth` is iterative
    #    and early-exits, so it never raises even on huge inputs.
    depth = _dict_depth(schema, RESULT_SCHEMA_MAX_DEPTH)
    if depth > RESULT_SCHEMA_MAX_DEPTH:
        errors.append(f"schema depth {depth} exceeds limit {RESULT_SCHEMA_MAX_DEPTH}")

    if errors:
        raise _SchemaShapeInvalid(errors)


# ---------------------------------------------------------------------------
# Internal helpers (DRY between validate_payload / check_schema_sanity)
# ---------------------------------------------------------------------------


def validate_shape(schema: dict[str, Any], payload: dict[str, Any]) -> None:
    """Validate `payload` against `schema` and raise `_SchemaShapeInvalid`.

    All errors are collected via `iter_errors` (not fail-fast) so the
    agent sees the complete picture in one round-trip.
    """
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if not errors:
        return
    messages = [_format_error(e) for e in errors]
    raise _SchemaShapeInvalid(messages)


# Pre-compiled regex to scrub quoted instance values from jsonschema's
# default error messages (e.g. "'hunter2' is not of type 'number'").
# Used by `_format_error` only for unknown validators where we fall back
# to the raw message — protects D6 invariant for validators not in the
# desc_map.
_QUOTED_VALUE = re.compile(r"'[^']*'")


def _format_error(error: jsonschema.ValidationError) -> str:
    """Render a single `ValidationError` to a stable, agent-friendly string.

    **D6 invariant**: never includes the raw instance value, absolute
    paths, or any fragment that could leak payload content. Server-side
    logs retain full detail via `logging.getLogger("pipeflow_mcp")`.

    Strategy: replace jsonschema's default messages (which embed the
    instance value, e.g. `"'hunter2' is not of type 'number'"`) with
    a generic description keyed on validator + path. For the few
    validators not in `desc_map`, fall back to a sanitized
    `error.message` with quoted instance values redacted.
    """
    path = "/".join(str(p) for p in error.absolute_path) or "<root>"
    validator = error.validator
    desc_map = {
        # Type family
        "type": "value type does not match schema",
        # NOTE: `required` is intentionally NOT in desc_map — it falls
        # through to the dedicated branch below that includes the missing
        # property name from `error.message` (structural metadata, D6).
        "additionalProperties": "unexpected additional property",
        "unevaluatedProperties": "unexpected unevaluated property",
        # Combinators (often need branch-level context — see F12)
        "oneOf": "value does not match any oneOf branch",
        "anyOf": "value does not match any anyOf branch",
        "allOf": "value does not satisfy all allOf branches",
        "not": "value must not match not schema",
        # Const / enum
        "const": "value not equal to const",
        "enum": "value not in allowed enum",
        # Numeric
        "minimum": "value below minimum",
        "maximum": "value above maximum",
        "exclusiveMinimum": "value below exclusive minimum",
        "exclusiveMaximum": "value above exclusive maximum",
        "multipleOf": "value not a multiple of multipleOf",
        # String
        "minLength": "string shorter than minLength",
        "maxLength": "string longer than maxLength",
        "pattern": "string does not match pattern",
        "format": "string does not match format",
        # Array
        "minItems": "array shorter than minItems",
        "maxItems": "array longer than maxItems",
        "uniqueItems": "array items are not unique",
        "contains": "array does not contain required item",
        "minContains": "array contains fewer than minContains items",
        "maxContains": "array contains more than maxContains items",
        # Object
        "minProperties": "object has fewer than minProperties keys",
        "maxProperties": "object has more than maxProperties keys",
        "patternProperties": "object property does not match patternProperties",
        "propertyNames": "object property name does not match propertyNames",
        "dependencies": "object dependency not satisfied",
        "dependentRequired": "object dependent required field missing",
        "dependentSchemas": "object dependent schema not satisfied",
        # Conditional
        "if": "if condition failed",
    }
    desc = desc_map.get(str(validator))
    if desc is not None:
        return f"{path}: {desc}"
    if validator == "required":
        # `error.message` is e.g. "'foo' is a required property" — the
        # missing property name is structural metadata, not user data.
        missing = getattr(error, "message", "")
        return f"{path}: {missing}"
    # Unknown validator — fall back to sanitized error.message.
    sanitized = _QUOTED_VALUE.sub("'<value>'", error.message)
    return f"{path}: {sanitized}"


def _dict_depth(obj: Any, limit: int) -> int:
    """Iterative max nesting depth of dict/list structures, bounded by `limit`.

    Returns `min(actual_depth, limit + 1)` so the caller can compare
    against `limit`. Early-exits when the limit is exceeded — never
    walks the full structure on adversarial input.

    Cycle-safe: tracks `id()` of dict/list containers already on the
    stack to avoid infinite recursion on cyclic refs.

    Scalars (int/str/bool/None) contribute 0. A flat dict `{a: 1}` has
    depth 1 (the dict itself).
    """
    max_depth = 0
    seen: set[int] = set()
    # Stack holds (node, depth). Depth is the depth of `node` if node is
    # a dict/list; otherwise unused (we don't bump max_depth for scalars).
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

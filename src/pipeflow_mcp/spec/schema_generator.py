"""Schema generator — auto-generate JSON Schema Draft 2020-12 from L3 DCP types.

Design decision D2 (design.md): use Pydantic TypeAdapter + GenerateJsonSchema
subclass rather than hand-rolling a type mapper. This guarantees correctness
via Pydantic's test suite and avoids maintaining a parallel type mapping.

Three generators:
  - json_schema_from_dataclass(): from Python dataclass/TypedDict → JSON Schema
  - build_fsm_schema(): from FSM transition matrix → statemachine schema
  - build_error_schema(): from error class hierarchy → error × recovery schema
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import TypeAdapter
from pydantic.json_schema import GenerateJsonSchema

from pipeflow_mcp.fsm import states as _s
from pipeflow_mcp.fsm.machine import _VALID_TRANSITIONS

__all__ = [
    "PipeflowSchemaGenerator",
    "build_error_schema",
    "build_fsm_schema",
    "json_schema_from_dataclass",
    "json_schema_from_typeddict",
    "_type_to_json_schema",
]

# JSON Schema Draft 2020-12 dialect URI.
_DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"


class PipeflowSchemaGenerator(GenerateJsonSchema):
    """Custom schema generator that adds $schema dialect declaration."""

    def generate(self, schema: Mapping[str, Any], mode: Literal["validation", "serialization"] = "validation") -> dict[str, Any]:
        json_schema = super().generate(schema, mode=mode)
        json_schema["$schema"] = _DRAFT_2020_12
        return json_schema


def _type_to_json_schema(tp: type) -> dict[str, Any]:
    """Map a Python type to its JSON Schema Draft 2020-12 representation.

    Delegates to Pydantic TypeAdapter (design decision D2). Covers:
    str, int, float, bool, None, list[T], dict[str,T],
    Optional[T], Enum, dataclass, TypedDict.

    Provided for RFC-004 §7.9 interface compliance.
    """
    ta: TypeAdapter[Any] = TypeAdapter(tp)
    return ta.json_schema(schema_generator=PipeflowSchemaGenerator)


def json_schema_from_dataclass(dc: type) -> dict[str, Any]:
    """Generate JSON Schema Draft 2020-12 from a dataclass or TypedDict.

    Uses Pydantic TypeAdapter for type mapping. The output is guaranteed
    to pass ``jsonschema.Draft202012Validator.check_schema()``.
    """
    ta: TypeAdapter[Any] = TypeAdapter(dc)
    schema = ta.json_schema(schema_generator=PipeflowSchemaGenerator)
    # Special handling: PipelineMetadata allows additional properties
    if dc.__name__ == "PipelineMetadata":
        schema["additionalProperties"] = True
    return schema


def json_schema_from_typeddict(td: type) -> dict[str, Any]:
    """Generate JSON Schema Draft 2020-12 from a TypedDict.

    Alias for ``json_schema_from_dataclass()`` — Pydantic TypeAdapter
    handles both dataclasses and TypedDicts uniformly (design decision D2).
    Provided for RFC-004 §7.9 interface compatibility.
    """
    return json_schema_from_dataclass(td)


# ---------------------------------------------------------------------------
# FSM schema (L2 SMP → L4 ISP)
# ---------------------------------------------------------------------------

# Idempotent (state, action) pairs — from orchestration/advance.py
_IDEMPOTENT: dict[str, list[str]] = {
    "succeeded": ["complete"],
    "failed": ["fail"],
    "skipped": ["skip"],
}

# Precondition descriptions per action
_PRECONDITION_DESCRIPTIONS: dict[str, list[dict[str, str]]] = {
    "start": [
        {
            "type": "cross_stage_order",
            "description": "all predecessors with lower ordinal must be succeeded or skipped",
        },
        {
            "type": "time_budget",
            "description": "elapsed time must not exceed time_budget_seconds",
        },
        {
            "type": "data_readiness",
            "description": "all fields declared in stage.reads[required=true] must have been produced by a succeeded predecessor stage",
        },
    ],
    "complete": [
        {
            "type": "result_validation",
            "description": "if result_schema is set, result must validate against it",
        },
    ],
    "retry": [
        {
            "type": "retry_limit",
            "description": "retry count must be less than max_retries",
        },
    ],
}


def build_fsm_schema() -> dict[str, Any]:
    """Build the complete FSM schema from the transition matrix.

    Returns a dict with:
      - states: list of all FSM states
      - actions: list of all FSM actions
      - transitions: list of valid transitions with preconditions
      - idempotent: list of (state, action) pairs that are idempotent
    """
    # Collect all actions from transitions
    actions = sorted({t["trigger"] for t in _VALID_TRANSITIONS})

    transitions: list[dict[str, Any]] = []
    for t in _VALID_TRANSITIONS:
        entry: dict[str, Any] = {
            "from": t["source"],
            "action": t["trigger"],
            "to": t["dest"],
            "preconditions": _PRECONDITION_DESCRIPTIONS.get(t["trigger"], []),
        }
        transitions.append(entry)

    idempotent: list[dict[str, str]] = [
        {"state": state, "action": action}
        for state, actions in _IDEMPOTENT.items()
        for action in actions
    ]

    return {
        "states": list(_s.ALL_STATES),
        "actions": actions,
        "transitions": transitions,
        "idempotent": idempotent,
    }


# ---------------------------------------------------------------------------
# Error schema (errors/ → L4 ISP)
# ---------------------------------------------------------------------------

# Error category mapping: client vs internal
_CLIENT_ERRORS: list[str] = [
    "PipelineNotFound",
    "StageNotFound",
    "AnnotationNotFound",
    "IllegalTransition",
    "StageOrderViolation",
    "MaxRetriesExceeded",
    "StageResultInvalid",
    "CreateInputInvalid",
    "AppendInputInvalid",
    "AnnotationInputInvalid",
    "InvalidPathError",
    "IterationConflictError",
    "YAMLSpecError",
    "ReportTypeUnknown",
    "ReportSchemaValidationError",
    "CursorFilterMismatch",
    "InvalidCursor",
]

_INTERNAL_ERRORS: list[str] = [
    "TimeBudgetExceeded",
    "RateLimitExceeded",
    "ShuttingDown",
    "DiskFull",
    "DatabaseCorrupt",
    "DatabaseBusy",
]

# Recovery strategies per error
_RECOVERY_STRATEGIES: dict[str, dict[str, str]] = {
    "PipelineNotFound": {"strategy": "check_pipeline_id", "description": "Verify the pipeline_id exists and is not soft-deleted"},
    "StageNotFound": {"strategy": "check_stage_id", "description": "Verify the stage_id exists within the pipeline"},
    "AnnotationNotFound": {"strategy": "check_annotation_key", "description": "Verify the annotation key exists for the stage"},
    "IllegalTransition": {"strategy": "check_valid_transitions", "description": "Query _transitions to see available actions for current state"},
    "StageOrderViolation": {"strategy": "resolve_predecessor", "description": "Retry or skip the blocking predecessor stage first"},
    "MaxRetriesExceeded": {"strategy": "reset_or_new_iteration", "description": "Reset pipeline or create a new iteration to reset retry budget"},
    "StageResultInvalid": {"strategy": "fix_result", "description": "Fix the result to conform to result_schema, then retry complete"},
    "TimeBudgetExceeded": {"strategy": "increase_budget_or_abort", "description": "Increase time_budget_seconds in metadata or abort the pipeline"},
    "CreateInputInvalid": {"strategy": "fix_input", "description": "Fix the invalid input fields and retry create"},
    "AppendInputInvalid": {"strategy": "fix_input", "description": "Fix the invalid input fields and retry append"},
    "AnnotationInputInvalid": {"strategy": "fix_input", "description": "Fix the invalid input fields and retry upsert"},
    "ShuttingDown": {"strategy": "wait_and_retry", "description": "Server is draining; wait for restart"},
    "DiskFull": {"strategy": "free_space", "description": "Free disk space and retry"},
    "DatabaseCorrupt": {"strategy": "restore_backup", "description": "Restore database from backup"},
    "DatabaseBusy": {"strategy": "retry_with_backoff", "description": "Retry the operation with exponential backoff"},
    "InvalidPathError": {"strategy": "fix_path", "description": "Fix the file path and retry"},
    "IterationConflictError": {"strategy": "use_new_iteration", "description": "Create a new pipeline with incremented iteration"},
    "RateLimitExceeded": {"strategy": "wait_and_retry", "description": "Wait for rate limit window to reset"},
    "YAMLSpecError": {"strategy": "fix_yaml", "description": "Fix the YAML spec syntax and retry"},
    "ReportTypeUnknown": {"strategy": "use_valid_type", "description": "Use one of the valid report types"},
    "ReportSchemaValidationError": {"strategy": "fix_payload", "description": "Fix the report payload to match the schema"},
    "CursorFilterMismatch": {"strategy": "use_consistent_filter", "description": "Use the same filter as the original query or start a new page"},
    "InvalidCursor": {"strategy": "start_fresh", "description": "Discard the cursor and start a new paginated query"},
}


def build_error_schema() -> dict[str, dict[str, Any]]:
    """Build error type → {category, recovery} mapping.

    Returns a dict keyed by error class name, each with:
      - category: "client" or "internal"
      - recovery: {strategy, description}
    """
    result: dict[str, dict[str, Any]] = {}
    all_errors = _CLIENT_ERRORS + _INTERNAL_ERRORS
    for name in all_errors:
        category = "client" if name in _CLIENT_ERRORS else "internal"
        entry: dict[str, Any] = {"category": category}
        if name in _RECOVERY_STRATEGIES:
            entry["recovery"] = _RECOVERY_STRATEGIES[name]
        result[name] = entry
    return result

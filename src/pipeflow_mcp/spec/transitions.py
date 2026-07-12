"""HATEOAS _transitions computation (RFC-004 §9.3–9.4 / L5 OPP).

For a given stage, compute the list of available actions with
blocking reasons (cross_stage_order, time_budget, data_readiness,
retry_limit) and suggested_tool entries.
"""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.fsm import states as _s
from pipeflow_mcp.fsm.machine import _IDEMPOTENT, _VALID_TRANSITIONS

__all__ = ["compute_transitions"]


def _get_idempotent_pairs() -> frozenset[tuple[str, str]]:
    """Build idempotent pairs from the FSM layer's _IDEMPOTENT map."""
    return frozenset(
        (state, action)
        for state, actions in _IDEMPOTENT.items()
        for action in actions
    )


def compute_transitions(
    stage: Any,
    all_stages: list[Any],
    retry_remaining: int,
    time_budget_ok: bool,
    data_readiness: dict[str, bool],
) -> list[dict[str, Any]]:
    """Compute HATEOAS _transitions for a stage.

    Args:
        stage: The current stage.
        all_stages: All stages in the pipeline (for cross-stage checks).
        retry_remaining: Remaining retry budget for this stage.
        time_budget_ok: True if time budget has not been exceeded.
        data_readiness: Mapping of field_name → ready (bool) from
            build_readiness().

    Returns:
        List of action entries + optional suggested_tool entries.
    """
    transitions: list[dict[str, Any]] = []
    current_state = stage.state.value

    for t in _VALID_TRANSITIONS:
        if t["source"] != current_state:
            continue

        action = t["trigger"]

        # Skip idempotent self-actions — they're not real transitions.
        if (current_state, action) in _get_idempotent_pairs():
            continue

        entry: dict[str, Any] = {
            "action": action,
            "tool": "pipeflow_stage_advance",
            "params": {
                "pipeline_id": stage.pipeline_id,
                "stage_id": stage.stage_id,
                "action": action,
            },
            "available": True,
            "blocked_by": [],
        }

        if action == "start":
            _check_start_preconditions(
                entry, stage, all_stages, time_budget_ok, data_readiness
            )

        if action == "retry":
            _check_retry_preconditions(entry, retry_remaining, stage)

        # suggested_tool: when stage has executor and start is valid
        if action == "start" and stage.executor is not None:
            transitions.append({
                "type": "suggested_tool",
                "tool": stage.executor.tool_name,
                "server": stage.executor.server_name or None,
                "params": {
                    "pipeline_id": stage.pipeline_id,
                    "stage_id": stage.stage_id,
                    "action": "start",
                    "config": stage.executor.config,
                },
                "available": entry["available"],
            })

        transitions.append(entry)

    return transitions


def _check_start_preconditions(
    entry: dict[str, Any],
    stage: Any,
    all_stages: list[Any],
    time_budget_ok: bool,
    data_readiness: dict[str, bool],
) -> None:
    """Check preconditions for the start action."""
    # A: cross_stage_order
    for other in all_stages:
        if other.ordinal < stage.ordinal and other.state.value not in (
            _s.SUCCEEDED,
            _s.SKIPPED,
        ):
            entry["available"] = False
            entry["blocked_by"].append({
                "type": "cross_stage_order",
                "stage_id": other.stage_id,
                "state": other.state.value,
                "reason": (
                    f"predecessor stage {other.stage_id} is in state "
                    f"{other.state.value}"
                ),
            })

    # B: time_budget
    if not time_budget_ok:
        entry["available"] = False
        entry["blocked_by"].append({
            "type": "time_budget",
            "reason": "time budget exhausted",
        })

    # C: data_readiness (advisory — marks unavailable but doesn't raise)
    for field_name, ready in data_readiness.items():
        if not ready:
            entry["available"] = False
            entry["blocked_by"].append({
                "type": "data_readiness",
                "field": field_name,
                "reason": f"required input '{field_name}' not yet available",
            })


def _check_retry_preconditions(
    entry: dict[str, Any],
    retry_remaining: int,
    stage: Any,
) -> None:
    """Check retry_limit precondition."""
    if retry_remaining <= 0:
        entry["available"] = False
        entry["blocked_by"].append({
            "type": "retry_limit",
            "current": stage.max_retries - retry_remaining,
            "maximum": stage.max_retries,
            "reason": "retry budget exhausted",
        })
    else:
        entry["remaining"] = retry_remaining

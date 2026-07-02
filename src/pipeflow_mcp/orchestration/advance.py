"""`advance_stage` orchestrator (v3.2 §6.1, §6.3, §6.4, §6.7, §6.9).

This is the **only** state-mutator orchestrator. The check pipeline
runs inside a single `transaction()`:

  1. load stage + verify pipeline match
  2. idempotency check (v3.2 §2.4) — short-circuit BEFORE FSM
  3. cross-stage order check (v3.2 §6.3) — failed predecessors BLOCK
  4. retry count check (v3.2 §6.4) — via hook bus (policy module)
  5. time budget check (v3.2 §6.7) — via hook bus (policy module)
  6. **result validation** — via hook bus (validate module)
  7. FSM trigger + stage row update
  8. append `type='transition'` event
  9. commit

v1.0.0: checks 4-6 always delegate to loaded modules via hook bus.
Core fallback paths removed.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import transitions

from pipeflow_mcp.errors import (
    CreateInputInvalid,
    IllegalTransition,
    StageNotFound,
    StageOrderViolation,
    StageResultInvalid,
)
from pipeflow_mcp.fsm import set_state as fsm_set_state
from pipeflow_mcp.fsm import state as fsm_state
from pipeflow_mcp.fsm import trigger as fsm_trigger
from pipeflow_mcp.models import (
    Event,
    EventType,
    Stage,
    StageState,
)
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import transaction

logger = logging.getLogger(__name__)

__all__ = ["advance_stage"]

# Module-level hook bus — set by server.py at startup (v0.4.0).
# When None (default), no hooks fire (backward-compatible with v0.3.0).
_hook_bus: Any = None


# Map FSM action -> terminal target state (for idempotent return) and the
# canonical action -> state mapping used by the FSM.
_ACTION_TO_STATE: dict[str, StageState] = {
    "start": StageState.RUNNING,
    "complete": StageState.SUCCEEDED,
    "fail": StageState.FAILED,
    "skip": StageState.SKIPPED,
    "retry": StageState.RUNNING,
}

# Idempotent: action that, on this state, is a no-op (return current).
_IDEMPOTENT: dict[StageState, frozenset[str]] = {
    StageState.SUCCEEDED: frozenset({"complete"}),
    StageState.FAILED: frozenset({"fail"}),
    StageState.SKIPPED: frozenset({"skip"}),
}


def advance_stage(
    db_path: str,
    pipeline_id: str,
    stage_id: str,
    action: str,
    result: dict[str, object] | None = None,
    error: str | None = None,
    reasoning: str | None = None,
) -> Stage:
    """Apply `action` to a stage; return the updated stage.

    Raises (in order):
    - `StageNotFound` — stage missing or `pipeline_id` mismatch
    - `StageOrderViolation` — start blocked by predecessor (v3.2 §6.3)
    - `MaxRetriesExceeded` — retry would equal/exceed `max_retries`
    - `TimeBudgetExceeded` — start after budget exhausted
    - `IllegalTransition` — FSM rejected (wraps `transitions.MachineError`)
    """
    if action not in _ACTION_TO_STATE:
        # Unknown action — treat as illegal. The FSM will also reject, but
        # the orchestrator surfaces a clear error before touching the DB.
        raise IllegalTransition(f"unknown action: {action!r}")

    # `result=` is only meaningful on `complete`. Reject it on any other
    # action so an agent that misuses the parameter gets a clear
    # envelope (CreateInputInvalid) instead of silent data loss (F8).
    if action != "complete" and result is not None:
        raise CreateInputInvalid(
            errors=[f"result= is only allowed on action='complete', got action={action!r}"]
        )

    now = datetime.now(UTC).isoformat()

    with transaction(db_path) as conn:
        # 1. load + verify pipeline match
        stage = stage_dao.get_by_pipeline_and_stage_id(conn, pipeline_id, stage_id)
        if stage is None:
            raise StageNotFound(stage_id=stage_id, pipeline_id=pipeline_id)

        # 2. idempotency check (BEFORE FSM, v3.2 §2.4)
        if action in _IDEMPOTENT.get(stage.state, frozenset()):
            return stage

        # 3. cross-stage order check (only for start, v3.2 §6.3)
        if action == "start":
            _check_cross_stage_order(conn, pipeline_id, stage)

        # 4. retry count check (only for retry, v3.2 §6.4).
        if action == "retry" and _hook_bus is not None and _hook_bus.has_capability("retry_limit"):
            _hook_bus._fire_before_advance(
                conn=conn, pipeline_id=pipeline_id, stage_id=stage_id,
                action=action, stage=stage,
            )

        # 5. time budget check (only for start, v3.2 §6.7).
        if action == "start" and _hook_bus is not None and _hook_bus.has_capability("time_budget"):
            _hook_bus._fire_before_advance(
                conn=conn, pipeline_id=pipeline_id, stage_id=stage_id,
                action=action, stage=stage,
            )

        # 6. result validation (via hook bus — validate module).
        if action == "complete" and stage.result_schema is not None:
            if result is not None:
                if _hook_bus is not None and _hook_bus.has_capability("result_validation"):
                    try:
                        _hook_bus._fire_before_advance(
                            conn=conn,
                            pipeline_id=pipeline_id,
                            stage_id=stage_id,
                            action=action,
                            stage=stage,
                            result=result,
                            reasoning=reasoning,
                        )
                    except StageResultInvalid as exc:
                        logger.warning(
                            "stage_result_invalid stage_id=%s size_bytes=%s depth=%s errors=%s",
                            stage_id,
                            exc.size_bytes,
                            exc.depth,
                            exc.errors,
                        )
                        logger.debug(
                            "stage_result_invalid_detail stage_id=%s errors=%s",
                            stage_id,
                            exc.errors,
                        )
                        raise
            else:
                # result is None but result_schema is set: skip validation
                # and record a warning event for agent visibility.
                logger.warning(
                    "stage_result_validation_skipped stage_id=%s reason=empty_result",
                    stage_id,
                )
                event_dao.append(
                    conn,
                    Event(
                        event_id=0,
                        pipeline_id=pipeline_id,
                        stage_id=stage_id,
                        type=EventType.WARNING,
                        action="validation_skipped",
                        from_state=stage.state.value,
                        to_state=None,
                        key=None,
                        payload={"reason": "empty_result"},
                        reasoning=reasoning,
                        timestamp=now,
                    ),
                )

        # 7. FSM trigger + stage row update
        # Sync FSM singleton to current stage's DB state (the FSM is
        # stage-agnostic; multiple stages share it).
        if fsm_state() != stage.state.value:
            fsm_set_state(stage.state.value)
        try:
            new_state_str = fsm_trigger(action)
        except transitions.MachineError as exc:
            raise IllegalTransition(str(exc)) from exc
        new_state = StageState(new_state_str)
        started_at = now if action == "start" else None
        completed_at = now if action in ("complete", "fail", "skip") else None
        stage_dao.update_state(
            conn,
            stage_id,
            new_state.value,
            result=result,
            error=error,
            started_at=started_at,
            completed_at=completed_at,
        )

        # 8. append event
        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                type=EventType.TRANSITION,
                action=action,
                from_state=stage.state.value,
                to_state=new_state.value,
                key=None,
                payload=_event_payload(result=result, error=error),
                reasoning=reasoning,
                timestamp=now,
            ),
        )

        # Re-fetch the updated stage row for the caller.
        updated = stage_dao.get(conn, stage_id)
        assert updated is not None  # we just updated it

    # — transaction committed, with block exited —

    # v0.9.0 HOOK-1: fire after_advance callbacks post-commit.
    if _hook_bus is not None:
        _hook_bus._fire_after_advance(
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            action=action,
            stage=stage,
            new_state=new_state.value,
            result=result,
            error=error,
            reasoning=reasoning,
        )

    return updated


def _check_cross_stage_order(
    conn: Any,
    pipeline_id: str,
    current_stage: Stage,
) -> None:
    """v3.2 §6.3: failed predecessors BLOCK subsequent starts."""
    for other in stage_dao.list_by_pipeline(conn, pipeline_id):
        if other.ordinal >= current_stage.ordinal:
            continue
        if other.state in (StageState.SUCCEEDED, StageState.SKIPPED):
            continue
        raise StageOrderViolation(
            f"predecessor stage {other.stage_id} (ordinal={other.ordinal}) "
            f"is in state {other.state.value!r}; must be succeeded or skipped"
        )


def _event_payload(
    result: dict[str, object] | None,
    error: str | None,
) -> dict[str, object] | None:
    payload: dict[str, object] = {}
    if result is not None:
        payload["result"] = result
    if error is not None:
        payload["error"] = error
    return payload or None

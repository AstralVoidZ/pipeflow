"""FSM layer (v3.2 §2). Pure stage state machine + derived pipeline state."""

from __future__ import annotations

from pipeflow_mcp.fsm import states
from pipeflow_mcp.fsm.derived import PipelineStateName, derive_pipeline_state
from pipeflow_mcp.fsm.machine import reset, set_state, state, trigger

__all__ = [
    "PipelineStateName",
    "derive_pipeline_state",
    "reset",
    "set_state",
    "state",
    "states",
    "trigger",
]

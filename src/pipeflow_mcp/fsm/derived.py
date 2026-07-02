"""Pure function: derive pipeline state from per-stage states (v3.2 §6.x).

Layer-isolation: this module does NOT import `pipeflow_mcp.models`. It
returns a `PipelineStateName` string literal (one of `init`, `in_progress`,
`completed`, `failed`). The orchestration layer maps the string to the
`pipeflow_mcp.models.PipelineState` enum when needed.

Rules (priority order, top wins):
- no stages                                                -> `init`
- all states in {`pending`}                                -> `init`
- all states in {`succeeded`, `skipped`}                   -> `completed`
- any state in {`failed`} with no later stage `running`    -> `failed`
- otherwise                                                -> `in_progress`

A `failed` stage "blocks" the pipeline if no later stage (higher `ordinal`)
is in `running` (i.e. the agent has not moved past the failure yet).
"""

from __future__ import annotations

from typing import Literal

from pipeflow_mcp.fsm import states as _s

PipelineStateName = Literal["init", "in_progress", "completed", "failed"]

__all__ = ["PipelineStateName", "derive_pipeline_state"]


def derive_pipeline_state(stages: list[tuple[str, int]]) -> PipelineStateName:
    """Return the derived pipeline state given per-stage `(state, ordinal)` tuples.

    `state` is one of the strings in `fsm.states.ALL_STATES`.
    """
    if not stages:
        return "init"

    states_set = {state for state, _ in stages}
    if states_set == {_s.PENDING}:
        return "init"
    if states_set and states_set <= {_s.SUCCEEDED, _s.SKIPPED}:
        return "completed"

    # Sorted by ordinal once.
    by_ordinal = sorted(stages, key=lambda x: x[1])

    # Find the lowest-ordinal FAILED stage. If the failure is followed by
    # any stage that has been advanced past pending (running/succeeded/
    # skipped), the agent moved past the failure -> in_progress. Otherwise
    # the failure blocks the pipeline -> failed.
    failed_stages = [(s, o) for s, o in by_ordinal if s == _s.FAILED]
    if failed_stages:
        # Use the lowest-ordinal FAILED; later failures are nested under
        # the first one's "blocker" check.
        first_state, first_ordinal = failed_stages[0]
        later = [st for st, o in by_ordinal if o > first_ordinal]
        if not later:
            return "failed"  # the failed stage is the last; blocks
        if any(s in (_s.RUNNING, _s.SUCCEEDED, _s.SKIPPED) for s in later):
            return "in_progress"
        return "failed"

    return "in_progress"

"""Unit tests for `orchestration.get_state` — pure-function tests only.

DB-dependent tests have been moved to tests/integration/test_get_state.py.

Covers:
- `_coerce_iteration` (defensive coercion logic).
- `StageSummary` dataclass validation.
- `PipelineSummary` default values.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from pipeflow_mcp.models import (
    PipelineState,
    PipelineSummary,
    StageState,
    StageSummary,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


# --- _coerce_iteration (defensive) ---


@pytest.mark.parametrize(
    "raw,expected",
    [
        (0, 0),
        (1, 1),
        (42, 42),
        ("5", 0),  # non-int -> 0
        (-1, 0),  # negative -> 0
        (None, 0),
        (1.5, 0),  # float not int
        (True, 0),  # bool rejected (avoid True==1 surprise)
    ],
)
def test_coerce_iteration(raw: object, expected: int) -> None:
    from pipeflow_mcp.orchestration.get_state import _coerce_iteration

    assert _coerce_iteration(raw) == expected


# --- StageSummary dataclass validation ---


def test_stage_summary_rejects_empty_stage_id() -> None:
    with pytest.raises(ValueError):
        StageSummary(
            stage_id="",
            name="x",
            state=StageState.PENDING,
            ordinal=0,
            iteration_num=0,
        )


def test_stage_summary_rejects_wrong_state_type() -> None:
    with pytest.raises(TypeError):
        StageSummary(
            stage_id="S1",
            name="x",
            state="pending",  # type: ignore[arg-type]
            ordinal=0,
            iteration_num=0,
        )


def test_pipeline_summary_stages_default_is_empty_list() -> None:
    """`PipelineSummary()` without `stages` arg defaults to empty list."""
    s = PipelineSummary(
        pipeline_id="P1",
        name="x",
        state=PipelineState.INIT,
        created_at=_now(),
    )
    assert s.stages == []

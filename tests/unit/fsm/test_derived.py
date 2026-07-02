"""Unit tests for `fsm.derive_pipeline_state`."""

from __future__ import annotations

import pytest

from pipeflow_mcp.fsm import derive_pipeline_state
from pipeflow_mcp.fsm import states as _s


@pytest.mark.parametrize(
    "stages,expected",
    [
        # Empty
        ([], "init"),
        # All pending
        ([(_s.PENDING, 0)], "init"),
        ([(_s.PENDING, 0), (_s.PENDING, 1)], "init"),
        # All succeeded/skipped
        ([(_s.SUCCEEDED, 0)], "completed"),
        ([(_s.SKIPPED, 0)], "completed"),
        ([(_s.SUCCEEDED, 0), (_s.SKIPPED, 1)], "completed"),
        # Any running (no failed)
        ([(_s.SUCCEEDED, 0), (_s.RUNNING, 1)], "in_progress"),
        ([(_s.PENDING, 0), (_s.RUNNING, 1)], "in_progress"),
        # Failed with no later running -> failed
        ([(_s.SUCCEEDED, 0), (_s.FAILED, 1)], "failed"),
        ([(_s.PENDING, 0), (_s.FAILED, 1)], "failed"),
        # Failed but later stage is running -> in_progress (agent moved past)
        ([(_s.FAILED, 0), (_s.RUNNING, 1)], "in_progress"),
        ([(_s.FAILED, 0), (_s.SUCCEEDED, 1)], "in_progress"),
        ([(_s.FAILED, 0), (_s.PENDING, 1), (_s.RUNNING, 2)], "in_progress"),
        # Mixed: pending + succeeded (early stage) + running (later)
        (
            [
                (_s.SUCCEEDED, 0),
                (_s.PENDING, 1),
                (_s.RUNNING, 2),
            ],
            "in_progress",
        ),
    ],
)
def test_derive_pipeline_state(stages: list[tuple[str, int]], expected: str) -> None:
    assert derive_pipeline_state(stages) == expected


def test_derived_returns_string_literal() -> None:
    """The function returns a string literal; orchestrator maps to enum."""
    out = derive_pipeline_state([(_s.PENDING, 0)])
    assert out in ("init", "in_progress", "completed", "failed")

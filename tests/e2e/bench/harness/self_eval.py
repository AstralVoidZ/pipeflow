"""Extract agent self-evaluation from DB annotations.

Queries the ``entries`` table for ``entry_type='annotation'`` with
``key='pipeflow_evaluation'`` on the last stage of the pipeline.
The annotation ``payload`` (JSON) contains 6-dimension ratings.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from e2e.shared.verdict import SelfEvalResult

_EVAL_DIMENSIONS = (
    "state_helpfulness",
    "fsm_clarity",
    "transitions_usefulness",
    "report_value",
    "error_recovery_ease",
    "overall_experience",
)


def _last_stage_id(db_path: str, pipeline_id: str) -> str | None:
    """Return the stage_id with the highest ordinal in the pipeline."""
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT stage_id FROM stages WHERE pipeline_id=? ORDER BY ordinal DESC LIMIT 1",
            (pipeline_id,),
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def extract_self_eval(db_path: str, pipeline_id: str) -> SelfEvalResult | None:
    """Extract agent self-evaluation from DB.

    Queries ``entries`` for ``entry_type='annotation'`` and
    ``key='pipeflow_evaluation'`` on the last stage.  Returns
    ``SelfEvalResult`` with None fields if no annotation found,
    or a warning if scores are out of 1-5 range.
    """
    stage_id = _last_stage_id(db_path, pipeline_id)
    if stage_id is None:
        return SelfEvalResult(warning="No stages found in pipeline")

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT payload FROM entries WHERE pipeline_id=? AND stage_id=? AND entry_type='annotation' AND key='pipeflow_evaluation'",
            (pipeline_id, stage_id),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return SelfEvalResult(warning="No pipeflow_evaluation annotation found")

    try:
        data: Any = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    except (json.JSONDecodeError, TypeError):
        return SelfEvalResult(warning="pipeflow_evaluation payload is not valid JSON")

    if not isinstance(data, dict):
        return SelfEvalResult(warning="pipeflow_evaluation payload is not a mapping")

    warnings: list[str] = []
    kwargs: dict[str, Any] = {}
    for dim in _EVAL_DIMENSIONS:
        val = data.get(dim)
        if val is not None:
            if not isinstance(val, int) or val < 1 or val > 5:
                warnings.append(f"{dim}={val!r} (expected int 1-5)")
                kwargs[dim] = None
            else:
                kwargs[dim] = val
        else:
            kwargs[dim] = None

    kwargs["feedback"] = data.get("feedback")
    if warnings:
        kwargs["warning"] = f"Invalid scores: {'; '.join(warnings)}"

    return SelfEvalResult(**kwargs)

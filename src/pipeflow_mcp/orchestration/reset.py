"""`reset_pipeline` orchestrator (v3.2 §6.9).

Reset is **append-only**:
- stages -> `pending`, clear result/error/started_at/completed_at
- annotations preserved (decision records)
- reports preserved (dashboard audit)
- events preserved + append one `type='reset'` event
- metadata preserved
- retry counter is **lifetime** (v3.2 §6.4): events remain, so the count
  survives reset.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.models import (
    Event,
    EventType,
    Pipeline,
)
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import transaction

__all__ = ["reset_pipeline"]


def reset_pipeline(db_path: str, pipeline_id: str) -> Pipeline:
    """Reset all stages to `pending`; preserve annotations/reports/events.

    Rejects when:
    - pipeline does not exist or is soft-deleted (`PipelineNotFound`)
    """
    now = datetime.now(UTC).isoformat()
    with transaction(db_path) as conn:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)

        stage_dao.reset_all_to_pending(conn, pipeline_id)

        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=None,
                type=EventType.RESET,
                action=None,
                from_state=None,
                to_state=None,
                key=None,
                payload=None,
                reasoning=None,
                timestamp=now,
                source="",
            ),
        )

        refreshed = pipeline_dao.get(conn, pipeline_id)
        assert refreshed is not None  # we just verified
        return refreshed

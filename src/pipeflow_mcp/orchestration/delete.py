"""`delete_pipeline` orchestrator (soft-delete)."""

from __future__ import annotations

from datetime import UTC, datetime

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.models import Event, EventType
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.db import transaction

__all__ = ["delete_pipeline"]


def delete_pipeline(db_path: str, pipeline_id: str) -> None:
    """Soft-delete the pipeline (set `deleted_at`).

    Rejects when:
    - pipeline does not exist or is already soft-deleted (`PipelineNotFound`)

    Child rows (stages, annotations, events, reports) are NOT cascade-
    deleted — they remain for audit.
    """
    now = datetime.now(UTC).isoformat()
    with transaction(db_path) as conn:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)

        pipeline_dao.soft_delete(conn, pipeline_id)
        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=None,
                type=EventType.DELETE,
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

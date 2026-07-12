"""`append_stage` orchestrator (v3.2 §3.1 ordinal max+1)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pipeflow_mcp.errors import AppendInputInvalid, PipelineNotFound
from pipeflow_mcp.models import (
    AppendResult,
    Event,
    EventType,
    Stage,
    StageInput,
    StageState,
)
from pipeflow_mcp.spec.result_validator import _SchemaShapeInvalid, check_schema_sanity
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import transaction

logger = logging.getLogger(__name__)

__all__ = ["append_stage"]


def append_stage(
    db_path: str,
    pipeline_id: str,
    stage: dict[str, Any],
) -> AppendResult:
    """Append a stage to the end of an existing pipeline.

    Rejects when:
    - pipeline does not exist or is soft-deleted (`PipelineNotFound`)
    - `stage` dict is missing `name` (`AppendInputInvalid`)

    The new stage's `ordinal` is `max(existing ordinals) + 1`. Default
    `max_retries=0`, `expected_reports={}` (v3.2 §3.5 / §6.4).

    Returns:
        AppendResult with the newly appended stage.
    """
    if not isinstance(stage, dict):
        raise AppendInputInvalid(errors=["stage must be a dict"])
    if not stage.get("name"):
        raise AppendInputInvalid(errors=["stage.name must be non-empty"])
    stage_input = StageInput(**stage)
    # Sanity check user-supplied result_schema (D4 symmetry with create).
    rs = stage.get("result_schema")
    if rs is not None:
        try:
            check_schema_sanity(rs)
        except _SchemaShapeInvalid as exc:
            logger.warning(
                "schema_sanity_invalid name=%s errors=%s",
                stage.get("name"),
                exc.errors,
            )
            raise AppendInputInvalid(errors=[f"stage.result_schema: {exc}"]) from exc

    now = datetime.now(UTC).isoformat()
    with transaction(db_path) as conn:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)

        existing = stage_dao.list_by_pipeline(conn, pipeline_id)
        next_ordinal = (max((s.ordinal for s in existing), default=-1)) + 1
        stage_id = uuid4().hex
        new_stage = Stage(
            stage_id=stage_id,
            pipeline_id=pipeline_id,
            name=stage_input.name,
            state=StageState.PENDING,
            ordinal=next_ordinal,
            result=None,
            error=None,
            started_at=None,
            completed_at=None,
            prompt=stage_input.prompt,
            artifact_path=stage_input.artifact_path,
            result_schema=stage_input.result_schema,
            max_retries=stage_input.max_retries,
            expected_reports=dict(stage_input.expected_reports),
            reads=stage_input.reads,
            writes=stage_input.writes,
            executor=stage_input.executor,
        )
        stage_dao.insert_many(conn, [new_stage])

        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                type=EventType.APPEND_STAGE,
                action=None,
                from_state=None,
                to_state=None,
                key=None,
                payload={"name": stage_input.name, "ordinal": next_ordinal},
                reasoning=None,
                timestamp=now,
                source="",
            ),
        )

        return AppendResult(stage=new_stage)

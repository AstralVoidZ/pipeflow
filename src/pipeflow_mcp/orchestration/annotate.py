"""Annotation orchestrator (B2 §2 + spec `pipeline-annotation`).

Three-tier query gradient (spec §"Three-tier query gradient"):

- `upsert_annotation(...)` — idempotent, returns `AnnotationSummary` (no `data`)
- `list_annotations(...)` — always returns `AnnotationSummary` (no `data`)
- `get_annotation(...)` — returns full `Annotation` (with `data`)

`upsert` writes a `type='annotate'` event so the audit trail captures
who-changed-what. The previous `payload.key` is also recorded for
replay (B1 used `type='annotation_upsert'`, but the canonical
`EventType.ANNOTATE` value is `annotate` per `models/event.py:20`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pipeflow_mcp.errors import (
    AnnotationInputInvalid,
    AnnotationNotFound,
    PipelineNotFound,
    StageNotFound,
)
from pipeflow_mcp.models import Annotation, AnnotationSummary, Event, EventType
from pipeflow_mcp.storage.dao import annotation as annotation_dao
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect, transaction

__all__ = [
    "get_annotation",
    "list_annotations",
    "upsert_annotation",
]


def upsert_annotation(
    db_path: str,
    pipeline_id: str,
    stage_id: str,
    key: str,
    data: dict[str, Any],
    reasoning: str | None = None,
) -> AnnotationSummary:
    """Idempotent upsert on `(pipeline_id, stage_id, key)`.

    Returns the `AnnotationSummary` (id + key + stage + created_at, no
    `data`). The full annotation can be retrieved with `get_annotation`.
    """
    if not isinstance(key, str) or not key:
        raise AnnotationInputInvalid(["key must be a non-empty str"])

    now = datetime.now(UTC).isoformat()

    with transaction(db_path) as conn:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        stage = stage_dao.get_by_pipeline_and_stage_id(conn, pipeline_id, stage_id)
        if stage is None:
            raise StageNotFound(stage_id=stage_id, pipeline_id=pipeline_id)

        full = annotation_dao.upsert(conn, pipeline_id, stage_id, key, data, reasoning)
        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                type=EventType.ANNOTATE,
                action="upsert",
                from_state=None,
                to_state=None,
                key=key,
                payload={"reasoning": reasoning} if reasoning else None,
                reasoning=reasoning,
                timestamp=now,
                source="",
            ),
        )
        return AnnotationSummary(
            annotation_id=full.annotation_id,
            stage_id=full.stage_id,
            key=full.key,
            created_at=full.created_at,
        )


def list_annotations(
    db_path: str,
    pipeline_id: str,
    stage_id: str | None = None,
    last_id: int | None = None,
    limit: int = 50,
) -> list[AnnotationSummary]:
    """Return `AnnotationSummary` rows for the pipeline (optionally filtered by stage)."""
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        return annotation_dao.list_summary_paginated(
            conn, pipeline_id, stage_id=stage_id, last_id=last_id, limit=limit
        )
    finally:
        conn.close()


def get_annotation(
    db_path: str,
    pipeline_id: str,
    stage_id: str,
    key: str,
) -> Annotation:
    """Return the full annotation (with `data`). Raises `AnnotationNotFound` if missing."""
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        ann = annotation_dao.get(conn, pipeline_id, stage_id, key)
        if ann is None:
            raise AnnotationNotFound(pipeline_id=pipeline_id, stage_id=stage_id, key=key)
        return ann
    finally:
        conn.close()

"""Cursor-paginated list orchestrators (C spec `pipeline-pagination`).

Four functions share the same contract:

    list_X(db_path, ..., cursor=None, limit=50) -> Page[Model]

Internal flow (per spec §6.18):
    1. Clamp `limit` to [1, 200]
    2. If `cursor` is given, decode it; check fingerprint matches the
       request's filter dict (raises `CursorFilterMismatch` if not)
    3. Single SQL: SELECT ... WHERE id > last_id ORDER BY id ASC LIMIT N+1
       (the extra row is the `has_more` peek)
    4. Single parallel SQL: SELECT COUNT(*) WHERE <filters>
    5. If got N+1 rows → truncate to N, has_more=True
    6. Encode next_cursor from the last kept row's id (only when has_more)
"""

from __future__ import annotations

from typing import Any, cast

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.models import (
    AnnotationSummary,
    Event,
    PipelineSummary,
    Report,
)
from pipeflow_mcp.pagination import Page, assert_fingerprint_matches, build_page, clamp_limit
from pipeflow_mcp.storage.dao import annotation as annotation_dao
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.db import connect

__all__ = [
    "list_annotations",
    "list_history",
    "list_pipelines",
    "list_reports",
]


def list_pipelines(
    db_path: str,
    metadata_filter: dict[str, Any] | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> Page[PipelineSummary]:
    """List non-deleted pipelines with cursor pagination."""
    clamped = clamp_limit(limit)
    last_id = assert_fingerprint_matches(cursor, metadata_filter)
    conn = connect(db_path)
    try:
        rows = pipeline_dao.list_paginated(
            conn, metadata_filter, cast("str | None", last_id), clamped + 1
        )
        has_more = len(rows) > clamped
        items = rows[:clamped]
        total = pipeline_dao.count(conn, metadata_filter)
    finally:
        conn.close()
    return build_page(
        items=items,
        total_count=total,
        limit=clamped,
        has_more=has_more,
        last_id_fn=lambda s: s.pipeline_id,
        filter_dict=metadata_filter,
    )


def list_history(
    db_path: str,
    pipeline_id: str,
    stage_id: str | None = None,
    event_types: list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> Page[Event]:
    """List events for a pipeline (or soft-deleted) with cursor pagination.

    Soft-deleted pipelines ARE accessible to history (audit integrity,
    per C-change §4.2 + v3.2 §6.9) — the cursor / pagination applies
    to the event log regardless. A pipeline_id that does not exist at
    all (no row in `pipelines`) DOES raise `PipelineNotFound`.
    """
    clamped = clamp_limit(limit)
    # The filter "identity" for fingerprinting includes every filterable
    # param so changing any of them invalidates the cursor.
    fingerprint_payload: dict[str, Any] = {
        "stage_id": stage_id,
        "event_types": sorted(event_types) if event_types else None,
        "since": since,
        "until": until,
    }
    last_id = assert_fingerprint_matches(cursor, fingerprint_payload)
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None:
            raise PipelineNotFound(pipeline_id)
        rows = event_dao.list_paginated(
            conn,
            pipeline_id,
            stage_id=stage_id,
            event_types=event_types,
            last_id=cast("int | None", last_id),
            limit=clamped + 1,
            since=since,
            until=until,
        )
        has_more = len(rows) > clamped
        items = rows[:clamped]
        total = event_dao.count(
            conn,
            pipeline_id,
            stage_id=stage_id,
            event_types=event_types,
            since=since,
            until=until,
        )
    finally:
        conn.close()
    return build_page(
        items=items,
        total_count=total,
        limit=clamped,
        has_more=has_more,
        last_id_fn=lambda e: e.event_id,
        filter_dict=fingerprint_payload,
    )


def list_annotations(
    db_path: str,
    pipeline_id: str,
    stage_id: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> Page[AnnotationSummary]:
    """List annotation summaries for a pipeline (no `data` field).

    Raises `PipelineNotFound` for missing/deleted pipelines — agent
    should not see annotation summaries of dead pipelines.
    """
    clamped = clamp_limit(limit)
    fingerprint_payload: dict[str, Any] = {"stage_id": stage_id}
    last_id = assert_fingerprint_matches(cursor, fingerprint_payload)
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        rows = annotation_dao.list_summary_paginated(
            conn,
            pipeline_id,
            stage_id=stage_id,
            last_id=cast("int | None", last_id),
            limit=clamped + 1,
        )
        has_more = len(rows) > clamped
        items = rows[:clamped]
        total = annotation_dao.count(conn, pipeline_id, stage_id=stage_id)
    finally:
        conn.close()
    return build_page(
        items=items,
        total_count=total,
        limit=clamped,
        has_more=has_more,
        last_id_fn=lambda a: a.annotation_id,
        filter_dict=fingerprint_payload,
    )


def list_reports(
    db_path: str,
    pipeline_id: str,
    stage_id: str | None = None,
    iteration_num: int | None = None,
    report_type: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> Page[Report]:
    """List full Report rows for a pipeline with cursor pagination."""
    clamped = clamp_limit(limit)
    fingerprint_payload: dict[str, Any] = {
        "stage_id": stage_id,
        "iteration_num": iteration_num,
        "report_type": report_type,
    }
    last_id = assert_fingerprint_matches(cursor, fingerprint_payload)
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        rows = report_dao.list_paginated(
            conn,
            pipeline_id,
            stage_id=stage_id,
            iteration_num=iteration_num,
            report_type=report_type,
            last_id=cast("int | None", last_id),
            limit=clamped + 1,
        )
        has_more = len(rows) > clamped
        items = rows[:clamped]
        total = report_dao.count(
            conn,
            pipeline_id,
            stage_id=stage_id,
            iteration_num=iteration_num,
            report_type=report_type,
        )
    finally:
        conn.close()
    return build_page(
        items=items,
        total_count=total,
        limit=clamped,
        has_more=has_more,
        last_id_fn=lambda r: r.report_id,
        filter_dict=fingerprint_payload,
    )

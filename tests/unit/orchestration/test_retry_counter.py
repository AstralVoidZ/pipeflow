"""Unit tests for `orchestration.retry_counter.count_retries`."""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.models import Event, EventType
from pipeflow_mcp.orchestration.retry_counter import count_retries
from pipeflow_mcp.storage.dao import event as event_dao


def _ev(action: str, stage_id: str = "S1") -> Event:
    return Event(
        event_id=0,
        pipeline_id="P1",
        stage_id=stage_id,
        type=EventType.TRANSITION,
        action=action,
        from_state="running",
        to_state="failed",
        key=None,
        payload=None,
        reasoning=None,
        timestamp="2026-01-01T00:00:00",
    )


def test_fresh_stage_returns_zero(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    assert count_retries(db_conn, "P1", "S1") == 0


def test_counts_only_retry_actions(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    event_dao.append(db_conn, _ev("start"))
    event_dao.append(db_conn, _ev("fail"))
    event_dao.append(db_conn, _ev("retry"))
    event_dao.append(db_conn, _ev("retry"))
    event_dao.append(db_conn, _ev("complete"))  # not a retry
    assert count_retries(db_conn, "P1", "S1") == 2


def test_counts_per_stage(db_conn: sqlite3.Connection, with_pipeline) -> None:
    pipeline, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1), ("S3", 2)])
    event_dao.append(db_conn, _ev("retry", stage_id="S1"))
    event_dao.append(db_conn, _ev("retry", stage_id="S1"))
    event_dao.append(db_conn, _ev("retry", stage_id="S2"))
    assert count_retries(db_conn, "P1", "S1") == 2
    assert count_retries(db_conn, "P1", "S2") == 1
    assert count_retries(db_conn, "P1", "S3") == 0


def test_does_not_count_other_action_types(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    # Append events with action='start' (not retry)
    event_dao.append(db_conn, _ev("start"))
    event_dao.append(db_conn, _ev("complete"))
    event_dao.append(db_conn, _ev("fail"))
    assert count_retries(db_conn, "P1", "S1") == 0

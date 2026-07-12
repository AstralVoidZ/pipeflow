"""Pagination integration tests with real DB.

Verifies cursor pagination across list_pipelines, list_history, and
list_reports, including cursor fingerprint mismatch detection.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import CursorFilterMismatch
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reports import submit_report
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect
from pipeflow_mcp.tools import read, report
from tests.helpers.report_schemas import register_all_schemas, reset_report_registry


@pytest.fixture(autouse=True)
def _register_schemas() -> None:
    register_all_schemas(reset=True)
    yield
    reset_report_registry()


class TestListPipelinesPagination:
    """list_pipelines cursor pagination with real DB."""

    def test_paginate_pipelines_with_limit(self, tmp_db: str) -> None:
        # Create 5 pipelines
        for i in range(5):
            create_pipeline(tmp_db, f"pipeline-{i}", [{"name": "s1"}])

        # Paginate with limit=2
        page1 = read.list_pipelines(limit=2, db_path=tmp_db)
        assert len(page1["items"]) == 2
        assert page1["next_cursor"] is not None
        assert page1["total_count"] == 5

        # Get second page
        cursor = page1["next_cursor"]
        page2 = read.list_pipelines(limit=2, cursor=cursor, db_path=tmp_db)
        assert len(page2["items"]) == 2
        assert page2["next_cursor"] is not None

        # Get third page
        cursor2 = page2["next_cursor"]
        page3 = read.list_pipelines(limit=2, cursor=cursor2, db_path=tmp_db)
        assert len(page3["items"]) == 1
        assert page3["next_cursor"] is None

    def test_paginate_all_pipelines_no_dups(self, tmp_db: str) -> None:
        """All paginated items are unique (no duplicates across pages)."""
        for i in range(5):
            create_pipeline(tmp_db, f"dedup-{i}", [{"name": "s1"}])

        seen_ids: set[str] = set()
        cursor = None
        for _ in range(10):  # safety limit
            page = read.list_pipelines(limit=2, cursor=cursor, db_path=tmp_db)
            for item in page["items"]:
                pid = item["pipeline_id"]
                assert pid not in seen_ids, f"duplicate pipeline_id: {pid}"
                seen_ids.add(pid)
            if not page["next_cursor"]:
                break
            cursor = page["next_cursor"]

        assert len(seen_ids) == 5


class TestListHistoryPagination:
    """list_history cursor pagination with real DB."""

    def test_paginate_history_with_limit(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, "history-test", [{"name": "s1", "max_retries": 2}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            # Create multiple events: start, fail, retry, complete
            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="oops")
            advance_stage(tmp_db, p.pipeline_id, sid, "retry")
            advance_stage(tmp_db, p.pipeline_id, sid, "complete")
        finally:
            conn.close()

        # Paginate with limit=2
        page1 = read.list_history(p.pipeline_id, limit=2, db_path=tmp_db)
        assert len(page1["items"]) == 2
        assert page1["next_cursor"] is not None
        # Create event + start + fail + retry + complete = 5 events
        assert page1["total_count"] == 5

        cursor = page1["next_cursor"]
        page2 = read.list_history(p.pipeline_id, limit=2, cursor=cursor, db_path=tmp_db)
        assert len(page2["items"]) == 2
        assert page2["next_cursor"] is not None

        cursor2 = page2["next_cursor"]
        page3 = read.list_history(p.pipeline_id, limit=2, cursor=cursor2, db_path=tmp_db)
        assert len(page3["items"]) == 1
        assert page3["next_cursor"] is None


class TestListReportsPagination:
    """list_reports cursor pagination with real DB."""

    def test_paginate_reports_with_limit(self, tmp_db: str) -> None:
        p = create_pipeline(
            tmp_db,
            "report-test",
            [{"name": "s1"}],
            metadata={"iteration": 1},
        ).pipeline

        # Submit 5 reports
        for i in range(5):
            submit_report(
                tmp_db,
                p.pipeline_id,
                "decision",
                {"choice": f"opt-{i}", "rationale": f"reason-{i}", "alternatives": []},
            )

        # Paginate with limit=2
        page1 = report.report_list(p.pipeline_id, limit=2, db_path=tmp_db)
        assert len(page1["items"]) == 2
        assert page1["next_cursor"] is not None
        assert page1["total_count"] == 5

        cursor = page1["next_cursor"]
        page2 = report.report_list(p.pipeline_id, limit=2, cursor=cursor, db_path=tmp_db)
        assert len(page2["items"]) == 2

        cursor2 = page2["next_cursor"]
        page3 = report.report_list(p.pipeline_id, limit=2, cursor=cursor2, db_path=tmp_db)
        assert len(page3["items"]) == 1
        assert page3["next_cursor"] is None


class TestCursorFingerprintMismatch:
    """Cursor fingerprint mismatch detection."""

    def test_mismatch_cursor_different_filter(self, tmp_db: str) -> None:
        """Using a cursor from one filter on a different filter raises CursorFilterMismatch."""
        from pipeflow_mcp.orchestration.queries import list_history as orch_list_history

        p = create_pipeline(tmp_db, "filter-test", [{"name": "s1"}, {"name": "s2"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            # Create enough events to get a cursor with limit=1
            advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")
            advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "complete")
            advance_stage(tmp_db, p.pipeline_id, stages[1].stage_id, "start")
        finally:
            conn.close()

        # Get cursor with stage_id filter (using orchestration layer directly)
        page_filtered = orch_list_history(
            tmp_db, p.pipeline_id, stage_id=stages[0].stage_id, limit=1,
        )
        if page_filtered.next_cursor:
            # Using that cursor with a different filter (no stage_id) should fail
            with pytest.raises(CursorFilterMismatch):
                orch_list_history(
                    tmp_db, p.pipeline_id, stage_id=None, cursor=page_filtered.next_cursor,
                )

    def test_mismatch_cursor_across_filters(self, tmp_db: str) -> None:
        """Cursor from filter A cannot be used with filter B."""
        from pipeflow_mcp.orchestration.queries import list_history as orch_list_history

        p = create_pipeline(tmp_db, "cross-filter-test", [{"name": "s1"}, {"name": "s2"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")
            advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "complete")
            advance_stage(tmp_db, p.pipeline_id, stages[1].stage_id, "start")
        finally:
            conn.close()

        # Get cursor with event_types filter
        page1 = orch_list_history(
            tmp_db, p.pipeline_id, event_types=["transition"], limit=1,
        )
        if page1.next_cursor:
            # Using that cursor with a different event_types filter should fail
            with pytest.raises(CursorFilterMismatch):
                orch_list_history(
                    tmp_db, p.pipeline_id, event_types=["create"], cursor=page1.next_cursor,
                )

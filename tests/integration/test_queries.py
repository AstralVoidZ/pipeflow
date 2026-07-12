"""Integration tests for orchestration/queries.py — paginated list functions."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.orchestration import create_pipeline
from pipeflow_mcp.orchestration.annotate import upsert_annotation
from pipeflow_mcp.orchestration.queries import (
    list_annotations,
    list_history,
    list_pipelines,
    list_reports,
)
from pipeflow_mcp.orchestration.reports import submit_report
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def _first_stage_id(tmp_db: str, pipeline_id: str) -> str:
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, pipeline_id)
    finally:
        conn.close()
    return stages[0].stage_id


class TestListPipelines:
    def test_returns_created_pipeline(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        page = list_pipelines(tmp_db)
        assert page.total_count >= 1
        ids = [pl.pipeline_id for pl in page.items]
        assert p.pipeline_id in ids

    def test_excludes_soft_deleted(self, tmp_db: str) -> None:
        p1 = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        p2 = create_pipeline(tmp_db, name="P2", stages=[{"name": "s2"}]).pipeline
        from pipeflow_mcp.orchestration.delete import delete_pipeline
        delete_pipeline(tmp_db, p2.pipeline_id)
        page = list_pipelines(tmp_db)
        ids = [pl.pipeline_id for pl in page.items]
        assert p1.pipeline_id in ids
        assert p2.pipeline_id not in ids

    def test_metadata_filter(self, tmp_db: str) -> None:
        p1 = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}], metadata={"env": "prod"}).pipeline
        create_pipeline(tmp_db, name="P2", stages=[{"name": "s2"}], metadata={"env": "dev"})
        page = list_pipelines(tmp_db, metadata_filter={"env": "prod"})
        assert page.total_count == 1
        assert page.items[0].pipeline_id == p1.pipeline_id

    def test_pagination_cursor(self, tmp_db: str) -> None:
        for i in range(5):
            create_pipeline(tmp_db, name=f"P{i}", stages=[{"name": f"s{i}"}])
        page1 = list_pipelines(tmp_db, limit=2)
        assert len(page1.items) == 2
        assert page1.next_cursor is not None
        page2 = list_pipelines(tmp_db, limit=2, cursor=page1.next_cursor)
        assert len(page2.items) == 2


class TestListHistory:
    def test_pipeline_not_found(self, tmp_db: str) -> None:
        with pytest.raises(PipelineNotFound):
            list_history(tmp_db, "NONEXISTENT")

    def test_returns_events_for_pipeline(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        page = list_history(tmp_db, p.pipeline_id)
        assert page.total_count >= 1


class TestListAnnotations:
    def test_pipeline_not_found(self, tmp_db: str) -> None:
        with pytest.raises(PipelineNotFound):
            list_annotations(tmp_db, "NONEXISTENT")

    def test_excludes_soft_deleted_pipeline(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        from pipeflow_mcp.orchestration.delete import delete_pipeline
        delete_pipeline(tmp_db, p.pipeline_id)
        with pytest.raises(PipelineNotFound):
            list_annotations(tmp_db, p.pipeline_id)

    def test_returns_annotation_summaries(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        sid = _first_stage_id(tmp_db, p.pipeline_id)
        upsert_annotation(tmp_db, p.pipeline_id, sid, "algo", {"choice": "x"})
        page = list_annotations(tmp_db, p.pipeline_id)
        assert page.total_count == 1
        assert page.items[0].key == "algo"

    def test_filter_by_stage(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}, {"name": "s2"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        finally:
            conn.close()
        upsert_annotation(tmp_db, p.pipeline_id, stages[0].stage_id, "k1", {})
        upsert_annotation(tmp_db, p.pipeline_id, stages[1].stage_id, "k2", {})
        page = list_annotations(tmp_db, p.pipeline_id, stage_id=stages[0].stage_id)
        assert page.total_count == 1
        assert page.items[0].key == "k1"


class TestListReports:
    def test_pipeline_not_found(self, tmp_db: str) -> None:
        with pytest.raises(PipelineNotFound):
            list_reports(tmp_db, "NONEXISTENT")

    def test_excludes_soft_deleted_pipeline(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        from pipeflow_mcp.orchestration.delete import delete_pipeline
        delete_pipeline(tmp_db, p.pipeline_id)
        with pytest.raises(PipelineNotFound):
            list_reports(tmp_db, p.pipeline_id)

    def test_returns_reports(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        sid = _first_stage_id(tmp_db, p.pipeline_id)
        submit_report(tmp_db, p.pipeline_id, "decision", {"choice": "A", "rationale": "best", "alternatives": ["B"]}, stage_id=sid)
        page = list_reports(tmp_db, p.pipeline_id)
        assert page.total_count == 1
        assert page.items[0].report_type == "decision"

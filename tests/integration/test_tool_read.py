"""Integration tests for tools/read.py — list_pipelines and list_history tool wrappers."""

from __future__ import annotations

import pytest

from pipeflow_mcp.orchestration import create_pipeline
from pipeflow_mcp.tools._errors import ToolError
from pipeflow_mcp.tools.read import list_history, list_pipelines


class TestListPipelinesTool:
    def test_returns_pipeline_list(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        result = list_pipelines(db_path=tmp_db)
        assert "items" in result
        ids = [item["pipeline_id"] for item in result["items"]]
        assert p.pipeline_id in ids

    def test_empty_result(self, tmp_db: str) -> None:
        result = list_pipelines(db_path=tmp_db)
        assert result["items"] == []
        assert result["total_count"] == 0

    def test_with_metadata_filter(self, tmp_db: str) -> None:
        p1 = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}], metadata={"env": "prod"}).pipeline
        create_pipeline(tmp_db, name="P2", stages=[{"name": "s2"}], metadata={"env": "dev"})
        result = list_pipelines(metadata_filter={"env": "prod"}, db_path=tmp_db)
        assert len(result["items"]) == 1
        assert result["items"][0]["pipeline_id"] == p1.pipeline_id

    def test_error_translated(self, tmp_db: str) -> None:
        with pytest.raises(ToolError):
            list_pipelines(db_path="/nonexistent/path/db.sqlite")


class TestListHistoryTool:
    def test_returns_event_list(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        result = list_history(p.pipeline_id, db_path=tmp_db)
        assert "items" in result
        assert result["total_count"] >= 1

    def test_pipeline_not_found_raises_tool_error(self, tmp_db: str) -> None:
        with pytest.raises(ToolError):
            list_history("NONEXISTENT", db_path=tmp_db)

    def test_with_stage_filter(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}, {"name": "s2"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao
        from pipeflow_mcp.storage.db import connect
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        finally:
            conn.close()
        result = list_history(p.pipeline_id, stage_id=stages[0].stage_id, db_path=tmp_db)
        assert "items" in result

"""Integration tests for tools/annotation.py — annotation tool wrappers."""

from __future__ import annotations

import pytest

from pipeflow_mcp.orchestration import create_pipeline
from pipeflow_mcp.orchestration.annotate import upsert_annotation
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect
from pipeflow_mcp.tools.annotation import annotation_get, annotation_list, annotation_upsert


def _first_stage_id(tmp_db: str, pipeline_id: str) -> str:
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, pipeline_id)
    finally:
        conn.close()
    return stages[0].stage_id


class TestAnnotationUpsert:
    def test_returns_annotation_summary(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        sid = _first_stage_id(tmp_db, p.pipeline_id)
        result = annotation_upsert(p.pipeline_id, sid, "algo", {"choice": "x"}, db_path=tmp_db)
        assert result["key"] == "algo"
        assert result["annotation_id"]

    def test_error_translation(self, tmp_db: str) -> None:
        from mcp.server.fastmcp.exceptions import ToolError
        with pytest.raises(ToolError):
            annotation_upsert("NONEXISTENT", "S1", "k", {}, db_path=tmp_db)


class TestAnnotationList:
    def test_returns_paginated_list(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        sid = _first_stage_id(tmp_db, p.pipeline_id)
        upsert_annotation(tmp_db, p.pipeline_id, sid, "note", {"v": 1})
        result = annotation_list(p.pipeline_id, db_path=tmp_db)
        assert result["total_count"] == 1
        assert result["items"][0]["key"] == "note"

    def test_filter_by_stage(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}, {"name": "s2"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        finally:
            conn.close()
        upsert_annotation(tmp_db, p.pipeline_id, stages[0].stage_id, "k1", {})
        upsert_annotation(tmp_db, p.pipeline_id, stages[1].stage_id, "k2", {})
        result = annotation_list(p.pipeline_id, stage_id=stages[0].stage_id, db_path=tmp_db)
        assert result["total_count"] == 1
        assert result["items"][0]["key"] == "k1"

    def test_error_translation(self, tmp_db: str) -> None:
        from mcp.server.fastmcp.exceptions import ToolError
        with pytest.raises(ToolError):
            annotation_list("NONEXISTENT", db_path=tmp_db)


class TestAnnotationGet:
    def test_returns_full_annotation(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, name="P1", stages=[{"name": "s1"}]).pipeline
        sid = _first_stage_id(tmp_db, p.pipeline_id)
        annotation_upsert(p.pipeline_id, sid, "algo", {"choice": "x"}, db_path=tmp_db)
        result = annotation_get(p.pipeline_id, sid, "algo", db_path=tmp_db)
        assert result["key"] == "algo"
        assert result["data"] == {"choice": "x"}

    def test_error_translation(self, tmp_db: str) -> None:
        from mcp.server.fastmcp.exceptions import ToolError
        with pytest.raises(ToolError):
            annotation_get("NONEXISTENT", "S1", "k", db_path=tmp_db)

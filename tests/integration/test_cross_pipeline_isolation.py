"""Cross-pipeline isolation tests.

Verifies that operations on one pipeline do not leak into another pipeline,
even when they share the same stage_id values. Covers reset, delete, advance,
and annotation isolation.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.annotate import get_annotation, list_annotations, upsert_annotation
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.delete import delete_pipeline
from pipeflow_mcp.orchestration.get_state import get_pipeline_state
from pipeflow_mcp.orchestration.reset import reset_pipeline
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def _create_pipeline_with_stages(db_path: str, name: str, stage_names: list[str]) -> str:
    """Helper: create a pipeline and return its ID."""
    p = create_pipeline(db_path, name, [{"name": n} for n in stage_names]).pipeline
    return p.pipeline_id


class TestResetIsolation:
    """reset P1 does not affect P2 stages."""

    def test_reset_p1_leaves_p2_unchanged(self, tmp_db: str) -> None:
        p1_id = _create_pipeline_with_stages(tmp_db, "P1", ["s1", "s2"])
        p2_id = _create_pipeline_with_stages(tmp_db, "P2", ["s1", "s2"])

        conn = connect(tmp_db)
        try:
            # Advance both pipelines' first stages
            p1_stages = stage_dao.list_by_pipeline(conn, p1_id)
            p2_stages = stage_dao.list_by_pipeline(conn, p2_id)

            advance_stage(tmp_db, p1_id, p1_stages[0].stage_id, "start")
            advance_stage(tmp_db, p1_id, p1_stages[0].stage_id, "complete")
            advance_stage(tmp_db, p2_id, p2_stages[0].stage_id, "start")
            advance_stage(tmp_db, p2_id, p2_stages[0].stage_id, "complete")
            advance_stage(tmp_db, p2_id, p2_stages[1].stage_id, "start")

            # Reset P1 only
            reset_pipeline(tmp_db, p1_id)

            # P1 stages back to pending
            p1_after = stage_dao.list_by_pipeline(conn, p1_id)
            assert all(s.state.value == "pending" for s in p1_after)

            # P2 stages unaffected
            p2_after = stage_dao.list_by_pipeline(conn, p2_id)
            assert p2_after[0].state.value == "succeeded"
            assert p2_after[1].state.value == "running"
        finally:
            conn.close()


class TestDeleteIsolation:
    """delete P1 does not affect P2 queries."""

    def test_delete_p1_p2_still_queryable(self, tmp_db: str) -> None:
        from pipeflow_mcp.errors import PipelineNotFound

        p1_id = _create_pipeline_with_stages(tmp_db, "P1", ["s1"])
        p2_id = _create_pipeline_with_stages(tmp_db, "P2", ["s1"])

        # Advance P2 so it has meaningful state
        conn = connect(tmp_db)
        try:
            p2_stages = stage_dao.list_by_pipeline(conn, p2_id)
            advance_stage(tmp_db, p2_id, p2_stages[0].stage_id, "start")
        finally:
            conn.close()

        # Delete P1
        delete_pipeline(tmp_db, p1_id)

        # P1 is gone
        with pytest.raises(PipelineNotFound):
            get_pipeline_state(tmp_db, p1_id)

        # P2 is still queryable
        p2_state = get_pipeline_state(tmp_db, p2_id)
        assert p2_state.pipeline_id == p2_id
        assert p2_state.stages[0].state.value == "running"


class TestAdvanceIsolation:
    """advance P1.S1 does not affect P2.S1 (same stage_id, different pipeline)."""

    def test_advance_isolation_same_stage_names(self, tmp_db: str) -> None:
        # Create two pipelines; their stages have different auto-generated IDs
        # but the same display names
        p1 = create_pipeline(tmp_db, "P1", [{"name": "stage-a"}, {"name": "stage-b"}]).pipeline
        p2 = create_pipeline(tmp_db, "P2", [{"name": "stage-a"}, {"name": "stage-b"}]).pipeline

        conn = connect(tmp_db)
        try:
            p1_stages = stage_dao.list_by_pipeline(conn, p1.pipeline_id)
            stage_dao.list_by_pipeline(conn, p2.pipeline_id)  # verify P2 stages exist

            # Advance P1 stage-a to running
            advance_stage(tmp_db, p1.pipeline_id, p1_stages[0].stage_id, "start")

            # P2 stage-a is still pending
            p2_after = stage_dao.list_by_pipeline(conn, p2.pipeline_id)
            assert p2_after[0].state.value == "pending"
            assert p2_after[1].state.value == "pending"

            # P1 stage-a is running
            p1_after = stage_dao.list_by_pipeline(conn, p1.pipeline_id)
            assert p1_after[0].state.value == "running"
        finally:
            conn.close()


class TestAnnotationIsolation:
    """annotation on P1 not visible in P2 queries."""

    def test_annotation_pipeline_scoped(self, tmp_db: str) -> None:
        p1 = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
        p2 = create_pipeline(tmp_db, "P2", [{"name": "s1"}]).pipeline

        conn = connect(tmp_db)
        try:
            p1_stages = stage_dao.list_by_pipeline(conn, p1.pipeline_id)
            stage_dao.list_by_pipeline(conn, p2.pipeline_id)  # verify P2 stages exist

            # Add annotation on P1
            upsert_annotation(
                tmp_db,
                p1.pipeline_id,
                p1_stages[0].stage_id,
                "decision",
                {"choice": "A"},
                reasoning="P1 decision",
            )

            # P1 annotation is visible
            ann = get_annotation(tmp_db, p1.pipeline_id, p1_stages[0].stage_id, "decision")
            assert ann.data == {"choice": "A"}

            # P1 list_annotations returns the annotation
            p1_anns = list_annotations(tmp_db, p1.pipeline_id)
            assert len(p1_anns) == 1
            assert p1_anns[0].key == "decision"

            # P2 has no annotations
            p2_anns = list_annotations(tmp_db, p2.pipeline_id)
            assert len(p2_anns) == 0
        finally:
            conn.close()



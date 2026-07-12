"""Unit tests: build_pipeline_graph (RFC-004 ISP-7)."""

from __future__ import annotations

from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.pipeline import StageState
from pipeflow_mcp.models.stage import Stage
from pipeflow_mcp.spec.pipeline_graph import build_pipeline_graph


def _make_stage(
    stage_id: str = "S1",
    ordinal: int = 0,
    state: StageState = StageState.PENDING,
    reads: list[FieldSpec] | None = None,
    writes: list[FieldSpec] | None = None,
) -> Stage:
    """Helper to build a Stage with sensible defaults."""
    return Stage(
        stage_id=stage_id,
        pipeline_id="P1",
        name=f"stage-{stage_id}",
        state=state,
        ordinal=ordinal,
        result=None,
        error=None,
        started_at=None,
        completed_at=None,
        prompt=None,
        artifact_path=None,
        result_schema=None,
        max_retries=0,
        expected_reports={},
        reads=reads or [],
        writes=writes or [],
    )


class TestBuildPipelineGraph:
    """Pipeline data-flow graph builder."""

    def test_normal_flow(self) -> None:
        """S1 writes 'model', S2 reads 'model' -> field has produced_by S1, consumed_by S2."""
        s1 = _make_stage(
            stage_id="S1",
            ordinal=0,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        s2 = _make_stage(
            stage_id="S2",
            ordinal=1,
            reads=[FieldSpec(name="model", type="ModelProtocol")],
        )
        result = build_pipeline_graph([s1, s2])
        field = result["fields"]["model"]
        assert field["produced_by"]["stage"] == "S1"
        assert len(field["consumed_by"]) == 1
        assert field["consumed_by"][0]["stage"] == "S2"

    def test_dangling_read_warning(self) -> None:
        """S1 reads 'config' but no stage writes it -> warning type 'dangling_read'."""
        s1 = _make_stage(
            stage_id="S1",
            ordinal=0,
            reads=[FieldSpec(name="config", type="dict")],
        )
        result = build_pipeline_graph([s1])
        warning_types = [w["type"] for w in result["warnings"]]
        assert "dangling_read" in warning_types
        dangling = [w for w in result["warnings"] if w["type"] == "dangling_read"][0]
        assert dangling["field"] == "config"

    def test_type_mismatch_warning(self) -> None:
        """S1 writes 'model' type 'ModelProtocol', S2 reads 'model' type 'dict' -> warning type 'type_mismatch'."""
        s1 = _make_stage(
            stage_id="S1",
            ordinal=0,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        s2 = _make_stage(
            stage_id="S2",
            ordinal=1,
            reads=[FieldSpec(name="model", type="dict")],
        )
        result = build_pipeline_graph([s1, s2])
        warning_types = [w["type"] for w in result["warnings"]]
        assert "type_mismatch" in warning_types
        mismatch = [w for w in result["warnings"] if w["type"] == "type_mismatch"][0]
        assert mismatch["field"] == "model"
        assert "S1" in mismatch["stages"]
        assert "S2" in mismatch["stages"]

    def test_unconsumed_produced_warning(self) -> None:
        """S1 writes 'log' but no stage reads it -> warning type 'unconsumed_produced'."""
        s1 = _make_stage(
            stage_id="S1",
            ordinal=0,
            writes=[FieldSpec(name="log", type="str")],
        )
        result = build_pipeline_graph([s1])
        warning_types = [w["type"] for w in result["warnings"]]
        assert "unconsumed_produced" in warning_types
        unconsumed = [w for w in result["warnings"] if w["type"] == "unconsumed_produced"][0]
        assert unconsumed["field"] == "log"

    def test_empty_reads_writes(self) -> None:
        """Stage with no reads/writes -> no fields, no warnings."""
        s1 = _make_stage(stage_id="S1", ordinal=0)
        result = build_pipeline_graph([s1])
        assert result["fields"] == {}
        assert result["warnings"] == []

    def test_pipeline_id_in_result(self) -> None:
        """build_pipeline_graph with pipeline_id includes it in result."""
        s1 = _make_stage(stage_id="S1", ordinal=0)
        result = build_pipeline_graph([s1], pipeline_id="P42")
        assert result["pipeline_id"] == "P42"

    def test_default_pipeline_id_empty(self) -> None:
        """build_pipeline_graph without pipeline_id defaults to empty string."""
        s1 = _make_stage(stage_id="S1", ordinal=0)
        result = build_pipeline_graph([s1])
        assert result["pipeline_id"] == ""

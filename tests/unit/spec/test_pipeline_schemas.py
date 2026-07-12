"""Unit tests: build_pipeline_schemas (RFC-004 ISP-8)."""

from __future__ import annotations

from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.pipeline import StageState
from pipeflow_mcp.models.stage import Stage
from pipeflow_mcp.models.stage_executor import StageExecutor
from pipeflow_mcp.spec.pipeline_schemas import build_pipeline_schemas


def _make_stage(
    stage_id: str = "S1",
    ordinal: int = 0,
    state: StageState = StageState.PENDING,
    reads: list[FieldSpec] | None = None,
    writes: list[FieldSpec] | None = None,
    result_schema: dict[str, object] | None = None,
    executor: StageExecutor | None = None,
) -> Stage:
    return Stage(
        stage_id=stage_id,
        pipeline_id="P1",
        name=stage_id,
        state=state,
        ordinal=ordinal,
        result=None,
        error=None,
        started_at=None,
        completed_at=None,
        prompt=None,
        artifact_path=None,
        result_schema=result_schema,
        max_retries=0,
        expected_reports={},
        reads=reads or [],
        writes=writes or [],
        executor=executor,
    )


class TestBuildPipelineSchemas:
    """build_pipeline_schemas: per-stage I/O contract resolution."""

    def test_from_stage_resolution(self) -> None:
        """S1 writes 'model', S2 reads 'model' -> S2 inputs.model.from_stage == 'S1'."""
        s1 = _make_stage(
            stage_id="S1",
            ordinal=0,
            writes=[FieldSpec(name="model", type="dict")],
        )
        s2 = _make_stage(
            stage_id="S2",
            ordinal=1,
            reads=[FieldSpec(name="model", type="dict")],
        )
        result = build_pipeline_schemas([s1, s2])
        s2_inputs = result["stages"]["S2"]["inputs"]
        assert "model" in s2_inputs
        assert s2_inputs["model"]["from_stage"] == "S1"

    def test_no_reads_writes(self) -> None:
        """Stage with empty reads/writes -> inputs={}, outputs={}."""
        stage = _make_stage(stage_id="S0", ordinal=0)
        result = build_pipeline_schemas([stage])
        entry = result["stages"]["S0"]
        assert entry["inputs"] == {}
        assert entry["outputs"] == {}

    def test_executor_present(self) -> None:
        """Stage with executor -> output has executor.tool_name."""
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            executor=StageExecutor(tool_name="build"),
        )
        result = build_pipeline_schemas([stage])
        executor = result["stages"]["S1"]["executor"]
        assert executor["tool_name"] == "build"

    def test_result_schema_present(self) -> None:
        """Stage with result_schema -> output has result_schema key."""
        schema: dict[str, object] = {"type": "object"}
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            result_schema=schema,
        )
        result = build_pipeline_schemas([stage])
        assert "result_schema" in result["stages"]["S1"]
        assert result["stages"]["S1"]["result_schema"] == schema

    def test_result_schema_untyped_when_none(self) -> None:
        """Stage without result_schema -> result_schema is 'untyped'."""
        stage = _make_stage(stage_id="S1", ordinal=0)
        result = build_pipeline_schemas([stage])
        assert result["stages"]["S1"]["result_schema"] == "untyped"

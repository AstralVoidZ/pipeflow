"""Unit tests: build_readiness (RFC-004 ISP-9)."""

from __future__ import annotations

from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.pipeline import StageState
from pipeflow_mcp.models.stage import Stage
from pipeflow_mcp.spec.readiness import build_readiness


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


class TestBuildReadiness:
    """Per-stage data readiness computation."""

    def test_all_inputs_satisfied(self) -> None:
        """Predecessor writes required field and is succeeded -> readiness 'ready'."""
        predecessor = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.SUCCEEDED,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=1,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="ModelProtocol")],
        )
        result = build_readiness([predecessor, consumer])
        s2 = result["stages"]["S2"]
        assert s2["readiness"] == "ready"
        assert s2["inputs"]["model"]["ready"] is True
        assert s2["inputs"]["model"]["from_stage"] == "S1"

    def test_missing_required_input(self) -> None:
        """No predecessor writes the required field -> readiness 'blocked', reason 'no producer stage declared'."""
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.PENDING,
            reads=[FieldSpec(name="config", type="dict")],
        )
        result = build_readiness([stage])
        s1 = result["stages"]["S1"]
        assert s1["readiness"] == "blocked"
        assert s1["inputs"]["config"]["ready"] is False
        assert s1["inputs"]["config"]["reason"] == "no producer stage declared"

    def test_producer_not_completed(self) -> None:
        """Predecessor writes the field but is still running -> readiness 'blocked'."""
        producer = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.RUNNING,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=1,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="ModelProtocol")],
        )
        result = build_readiness([producer, consumer])
        s2 = result["stages"]["S2"]
        assert s2["readiness"] == "blocked"
        assert s2["inputs"]["model"]["ready"] is False
        assert s2["inputs"]["model"]["reason"] == "producer stage not yet completed"
        assert s2["inputs"]["model"]["from_stage"] == "S1"
        assert s2["inputs"]["model"]["from_state"] == "running"

    def test_no_reads_means_ready(self) -> None:
        """Stage with empty reads -> readiness 'ready'."""
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.PENDING,
            reads=[],
        )
        result = build_readiness([stage])
        assert result["stages"]["S1"]["readiness"] == "ready"

    def test_optional_field_not_blocking(self) -> None:
        """Reads with required=False, no producer -> still 'ready'."""
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.PENDING,
            reads=[FieldSpec(name="hints", type="dict", required=False)],
        )
        result = build_readiness([stage])
        s1 = result["stages"]["S1"]
        assert s1["readiness"] == "ready"
        assert s1["inputs"]["hints"]["ready"] is False
        assert s1["inputs"]["hints"]["required"] is False

    def test_terminal_stage_complete(self) -> None:
        """Succeeded stage -> readiness 'complete'."""
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.SUCCEEDED,
        )
        result = build_readiness([stage])
        assert result["stages"]["S1"]["readiness"] == "complete"

    def test_skipped_predecessor_not_satisfied(self) -> None:
        """Skipped predecessor writes the field but is not succeeded -> readiness 'blocked'."""
        producer = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.SKIPPED,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=1,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="ModelProtocol")],
        )
        result = build_readiness([producer, consumer])
        s2 = result["stages"]["S2"]
        assert s2["readiness"] == "blocked"
        assert s2["inputs"]["model"]["ready"] is False
        assert s2["inputs"]["model"]["from_stage"] == "S1"
        assert s2["inputs"]["model"]["from_state"] == "skipped"

    def test_multi_producer_prefers_succeeded(self) -> None:
        """When multiple predecessors write the same field, a succeeded one satisfies readiness."""
        failed_producer = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.FAILED,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        succeeded_producer = _make_stage(
            stage_id="S1b",
            ordinal=1,
            state=StageState.SUCCEEDED,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=2,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="ModelProtocol")],
        )
        result = build_readiness([failed_producer, succeeded_producer, consumer])
        s2 = result["stages"]["S2"]
        assert s2["readiness"] == "ready"
        assert s2["inputs"]["model"]["ready"] is True
        assert s2["inputs"]["model"]["from_stage"] == "S1b"

    def test_failed_predecessor_blocks(self) -> None:
        """Failed predecessor writes the field but is not succeeded -> readiness 'blocked'."""
        producer = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.FAILED,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=1,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="ModelProtocol")],
        )
        result = build_readiness([producer, consumer])
        s2 = result["stages"]["S2"]
        assert s2["readiness"] == "blocked"
        assert s2["inputs"]["model"]["ready"] is False
        assert s2["inputs"]["model"]["from_stage"] == "S1"
        assert s2["inputs"]["model"]["from_state"] == "failed"

    def test_skipped_stage_complete(self) -> None:
        """Skipped stage -> readiness 'complete'."""
        stage = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.SKIPPED,
        )
        result = build_readiness([stage])
        assert result["stages"]["S1"]["readiness"] == "complete"

    def test_type_warning_on_mismatch(self) -> None:
        """Producer type ≠ consumer type -> input has type_warning."""
        producer = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.SUCCEEDED,
            writes=[FieldSpec(name="model", type="ModelProtocol")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=1,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="dict")],
        )
        result = build_readiness([producer, consumer])
        entry = result["stages"]["S2"]["inputs"]["model"]
        assert "type_warning" in entry
        assert "ModelProtocol" in entry["type_warning"]
        assert "dict" in entry["type_warning"]

    def test_no_type_warning_when_types_match(self) -> None:
        """Producer type == consumer type -> no type_warning."""
        producer = _make_stage(
            stage_id="S1",
            ordinal=0,
            state=StageState.SUCCEEDED,
            writes=[FieldSpec(name="model", type="dict")],
        )
        consumer = _make_stage(
            stage_id="S2",
            ordinal=1,
            state=StageState.PENDING,
            reads=[FieldSpec(name="model", type="dict")],
        )
        result = build_readiness([producer, consumer])
        entry = result["stages"]["S2"]["inputs"]["model"]
        assert "type_warning" not in entry

    def test_pipeline_id_in_result(self) -> None:
        """build_readiness with pipeline_id includes it in result."""
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.PENDING)
        result = build_readiness([stage], pipeline_id="P42")
        assert result["pipeline_id"] == "P42"

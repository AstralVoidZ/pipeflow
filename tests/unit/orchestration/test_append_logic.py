"""Pure unit tests for `orchestration.append_stage` — no DB, all DAOs mocked."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pipeflow_mcp.errors import AppendInputInvalid, PipelineNotFound
from pipeflow_mcp.models import Pipeline, PipelineState, Stage, StageState
from tests.conftest import MOCK_DB_PATH  # noqa: F401

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_DB_PATH = MOCK_DB_PATH
_PIPELINE_ID = "P1"

_PIPELINE = Pipeline(
    pipeline_id=_PIPELINE_ID,
    name="test-pipeline",
    state=PipelineState.IN_PROGRESS,
    metadata={},
    deleted_at=None,
    created_at="2026-01-01T00:00:00+00:00",
    updated_at="2026-01-01T00:00:00+00:00",
)

_SOFT_DELETED_PIPELINE = Pipeline(
    pipeline_id=_PIPELINE_ID,
    name="test-pipeline",
    state=PipelineState.IN_PROGRESS,
    metadata={},
    deleted_at="2026-01-02T00:00:00+00:00",
    created_at="2026-01-01T00:00:00+00:00",
    updated_at="2026-01-01T00:00:00+00:00",
)


def _make_stage(ordinal: int, stage_id: str = "S1") -> Stage:
    return Stage(
        stage_id=stage_id,
        pipeline_id=_PIPELINE_ID,
        name=f"stage-{ordinal}",
        state=StageState.SUCCEEDED,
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
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestAppendInputValidation:
    """Input validation that happens *before* any DAO call."""

    def test_missing_name_raises_append_input_invalid(self) -> None:
        """Stage dict without `name` raises AppendInputInvalid."""
        from pipeflow_mcp.orchestration.append import append_stage

        with pytest.raises(AppendInputInvalid, match="name"):
            append_stage(_DB_PATH, _PIPELINE_ID, {})

    def test_empty_name_raises_append_input_invalid(self) -> None:
        """Stage dict with empty `name` raises AppendInputInvalid."""
        from pipeflow_mcp.orchestration.append import append_stage

        with pytest.raises(AppendInputInvalid, match="name"):
            append_stage(_DB_PATH, _PIPELINE_ID, {"name": ""})

    def test_invalid_result_schema_raises_append_input_invalid(self) -> None:
        """Malformed result_schema raises AppendInputInvalid."""
        from pipeflow_mcp.orchestration.append import append_stage

        # A schema that is not a valid JSON Schema (e.g. type is a list with
        # duplicate values) should be caught by check_schema_sanity.
        bad_schema = {"type": ["string", "string"]}
        with pytest.raises(AppendInputInvalid, match="result_schema"):
            append_stage(
                _DB_PATH, _PIPELINE_ID, {"name": "s1", "result_schema": bad_schema}
            )


class TestAppendPipelineLookup:
    """Pipeline existence / soft-delete checks (DAO-mocked)."""

    @patch("pipeflow_mcp.orchestration.append.transaction")
    @patch("pipeflow_mcp.orchestration.append.pipeline_dao")
    def test_pipeline_not_found_raises(
        self, mock_pipeline_dao: MagicMock, mock_transaction: MagicMock
    ) -> None:
        """pipeline_dao.get returning None raises PipelineNotFound."""
        from pipeflow_mcp.orchestration.append import append_stage

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = None

        with pytest.raises(PipelineNotFound, match=_PIPELINE_ID):
            append_stage(_DB_PATH, _PIPELINE_ID, {"name": "s1"})

    @patch("pipeflow_mcp.orchestration.append.transaction")
    @patch("pipeflow_mcp.orchestration.append.pipeline_dao")
    def test_soft_deleted_pipeline_raises(
        self, mock_pipeline_dao: MagicMock, mock_transaction: MagicMock
    ) -> None:
        """pipeline_dao.get returning a soft-deleted pipeline raises PipelineNotFound."""
        from pipeflow_mcp.orchestration.append import append_stage

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = _SOFT_DELETED_PIPELINE

        with pytest.raises(PipelineNotFound, match=_PIPELINE_ID):
            append_stage(_DB_PATH, _PIPELINE_ID, {"name": "s1"})


class TestAppendOrdinalCalculation:
    """Ordinal is max(existing) + 1; default -1 when no stages exist."""

    @patch("pipeflow_mcp.orchestration.append.event_dao")
    @patch("pipeflow_mcp.orchestration.append.stage_dao")
    @patch("pipeflow_mcp.orchestration.append.transaction")
    @patch("pipeflow_mcp.orchestration.append.pipeline_dao")
    def test_ordinal_with_existing_stages(
        self,
        mock_pipeline_dao: MagicMock,
        mock_transaction: MagicMock,
        mock_stage_dao: MagicMock,
        mock_event_dao: MagicMock,
    ) -> None:
        """New stage ordinal = max(existing ordinals) + 1."""
        from pipeflow_mcp.orchestration.append import append_stage

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = _PIPELINE

        # Existing stages with ordinals 0, 1, 3 (gap is intentional).
        existing_stages = [
            _make_stage(0, "S0"),
            _make_stage(1, "S1"),
            _make_stage(3, "S3"),
        ]
        mock_stage_dao.list_by_pipeline.return_value = existing_stages
        mock_event_dao.append.return_value = 1

        result = append_stage(_DB_PATH, _PIPELINE_ID, {"name": "new-stage"}).stage

        # max ordinal is 3, so next ordinal should be 4.
        assert result.ordinal == 4
        # Verify stage_dao.insert_many was called with the new stage.
        mock_stage_dao.insert_many.assert_called_once()
        inserted_stages = mock_stage_dao.insert_many.call_args[0][1]
        assert len(inserted_stages) == 1
        assert inserted_stages[0].ordinal == 4

    @patch("pipeflow_mcp.orchestration.append.event_dao")
    @patch("pipeflow_mcp.orchestration.append.stage_dao")
    @patch("pipeflow_mcp.orchestration.append.transaction")
    @patch("pipeflow_mcp.orchestration.append.pipeline_dao")
    def test_ordinal_with_no_existing_stages(
        self,
        mock_pipeline_dao: MagicMock,
        mock_transaction: MagicMock,
        mock_stage_dao: MagicMock,
        mock_event_dao: MagicMock,
    ) -> None:
        """No existing stages => ordinal = 0 (max default=-1 + 1)."""
        from pipeflow_mcp.orchestration.append import append_stage

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = _PIPELINE
        mock_stage_dao.list_by_pipeline.return_value = []
        mock_event_dao.append.return_value = 1

        result = append_stage(_DB_PATH, _PIPELINE_ID, {"name": "first-stage"}).stage

        assert result.ordinal == 0

"""Pure unit tests for `orchestration.reset_pipeline` — no DB, all DAOs mocked."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.models import Pipeline, PipelineState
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


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestResetPipelineLookup:
    """Pipeline existence / soft-delete checks (DAO-mocked)."""

    @patch("pipeflow_mcp.orchestration.reset.transaction")
    @patch("pipeflow_mcp.orchestration.reset.pipeline_dao")
    def test_pipeline_not_found_raises(
        self, mock_pipeline_dao: MagicMock, mock_transaction: MagicMock
    ) -> None:
        """pipeline_dao.get returning None raises PipelineNotFound."""
        from pipeflow_mcp.orchestration.reset import reset_pipeline

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = None

        with pytest.raises(PipelineNotFound, match=_PIPELINE_ID):
            reset_pipeline(_DB_PATH, _PIPELINE_ID)

    @patch("pipeflow_mcp.orchestration.reset.transaction")
    @patch("pipeflow_mcp.orchestration.reset.pipeline_dao")
    def test_soft_deleted_pipeline_raises(
        self, mock_pipeline_dao: MagicMock, mock_transaction: MagicMock
    ) -> None:
        """pipeline_dao.get returning a soft-deleted pipeline raises PipelineNotFound."""
        from pipeflow_mcp.orchestration.reset import reset_pipeline

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = _SOFT_DELETED_PIPELINE

        with pytest.raises(PipelineNotFound, match=_PIPELINE_ID):
            reset_pipeline(_DB_PATH, _PIPELINE_ID)


class TestResetStageAndEvent:
    """Verify stage_dao.reset_all_to_pending and event_dao.append are called."""

    @patch("pipeflow_mcp.orchestration.reset.event_dao")
    @patch("pipeflow_mcp.orchestration.reset.stage_dao")
    @patch("pipeflow_mcp.orchestration.reset.transaction")
    @patch("pipeflow_mcp.orchestration.reset.pipeline_dao")
    def test_reset_all_to_pending_called(
        self,
        mock_pipeline_dao: MagicMock,
        mock_transaction: MagicMock,
        mock_stage_dao: MagicMock,
        mock_event_dao: MagicMock,
    ) -> None:
        """stage_dao.reset_all_to_pending is called with the correct pipeline_id."""
        from pipeflow_mcp.orchestration.reset import reset_pipeline

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = _PIPELINE

        reset_pipeline(_DB_PATH, _PIPELINE_ID)

        mock_stage_dao.reset_all_to_pending.assert_called_once_with(
            mock_conn, _PIPELINE_ID
        )

    @patch("pipeflow_mcp.orchestration.reset.event_dao")
    @patch("pipeflow_mcp.orchestration.reset.stage_dao")
    @patch("pipeflow_mcp.orchestration.reset.transaction")
    @patch("pipeflow_mcp.orchestration.reset.pipeline_dao")
    def test_reset_event_appended(
        self,
        mock_pipeline_dao: MagicMock,
        mock_transaction: MagicMock,
        mock_stage_dao: MagicMock,
        mock_event_dao: MagicMock,
    ) -> None:
        """event_dao.append is called with entry_type='reset'."""
        from pipeflow_mcp.orchestration.reset import reset_pipeline

        mock_conn = MagicMock()
        mock_transaction.return_value.__enter__ = MagicMock(return_value=mock_conn)
        mock_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_pipeline_dao.get.return_value = _PIPELINE

        reset_pipeline(_DB_PATH, _PIPELINE_ID)

        mock_event_dao.append.assert_called_once()
        event_arg = mock_event_dao.append.call_args[0][1]
        assert event_arg.type == "reset"
        assert event_arg.pipeline_id == _PIPELINE_ID

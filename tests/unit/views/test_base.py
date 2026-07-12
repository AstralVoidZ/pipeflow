"""Unit tests for views/_base.py — ViewError, _safe_get, _enum_value."""

from __future__ import annotations

import pytest

from pipeflow_mcp.models.pipeline import StageState
from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get


class TestViewError:
    def test_message(self) -> None:
        err = ViewError("bad input")
        assert str(err) == "bad input"
        assert isinstance(err, TypeError)


class TestSafeGet:
    def test_from_dict(self) -> None:
        obj = {"name": "test", "age": 25}
        assert _safe_get(obj, "name") == "test"
        assert _safe_get(obj, "missing", "default") == "default"

    def test_from_dataclass(self) -> None:
        from pipeflow_mcp.models.stage import Stage
        s = Stage(stage_id="S1", pipeline_id="P1", name="s1", state=StageState.PENDING,
                  ordinal=0, result=None, error=None, started_at=None, completed_at=None,
                  prompt=None, artifact_path=None, result_schema=None, max_retries=0,
                  expected_reports={})
        assert _safe_get(s, "stage_id") == "S1"
        assert _safe_get(s, "missing", None) is None

    def test_from_pydantic_model(self) -> None:
        from pipeflow_mcp.views import CreateResponse
        v = CreateResponse(pipeline_id="P1", name="p1", state="init",
                           stages=[], created_at="2026-01-01T00:00:00+00:00")
        assert _safe_get(v, "pipeline_id") == "P1"
        assert _safe_get(v, "missing", "x") == "x"


class TestEnumValue:
    def test_string_passthrough(self) -> None:
        assert _enum_value("running") == "running"

    def test_enum_coercion(self) -> None:
        assert _enum_value(StageState.RUNNING) == "running"

    def test_pending(self) -> None:
        assert _enum_value(StageState.PENDING) == "pending"


class TestFrozenModel:
    def test_extra_forbid(self) -> None:
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            FrozenModel(unknown_field="x")

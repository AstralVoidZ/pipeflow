"""Unit tests: StageExecutor dataclass."""

from __future__ import annotations

import pytest

from pipeflow_mcp.models.stage_executor import StageExecutor


class TestStageExecutor:
    """StageExecutor construction, defaults, and validation."""

    def test_all_fields(self) -> None:
        ex = StageExecutor(
            tool_name="senseframe_build",
            server_name="senseframe-mcp",
            config={"lr": 0.001},
        )
        assert ex.tool_name == "senseframe_build"
        assert ex.server_name == "senseframe-mcp"
        assert ex.config == {"lr": 0.001}

    def test_minimal_fields(self) -> None:
        ex = StageExecutor(tool_name="my_tool")
        assert ex.server_name == ""
        assert ex.config == {}

    def test_empty_tool_name_raises(self) -> None:
        with pytest.raises(ValueError, match="tool_name must be non-empty"):
            StageExecutor(tool_name="")

    def test_to_dict(self) -> None:
        ex = StageExecutor(tool_name="build", server_name="sf", config={"lr": 0.001})
        d = ex.to_dict()
        assert d["tool_name"] == "build"
        assert d["server_name"] == "sf"
        assert d["config"] == {"lr": 0.001}

    def test_to_dict_returns_copy(self) -> None:
        ex = StageExecutor(tool_name="t", config={"k": 1})
        d = ex.to_dict()
        d["config"]["k"] = 999
        assert ex.config["k"] == 1  # original unchanged

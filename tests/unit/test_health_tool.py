"""Unit tests: pipeflow_health tool (harden-pipeflow-operations)."""

from __future__ import annotations

from pipeflow_mcp.tools.health import health
from pipeflow_mcp.views.health import HealthView


def test_health_returns_expected_keys(tmp_db: str) -> None:
    result = health(db_path=tmp_db)
    assert "status" in result
    assert "db_connected" in result
    assert "tool_count" in result
    assert "uptime_seconds" in result


def test_health_db_connected_when_db_exists(tmp_db: str) -> None:
    result = health(db_path=tmp_db)
    assert result["db_connected"] is True


def test_health_view_validates() -> None:
    view = HealthView(status="ok", db_connected=True, tool_count=1, uptime_seconds=1.23)
    d = view.model_dump(mode="json")
    assert d["status"] == "ok"
    assert d["tool_count"] == 1

"""Unit tests for deep health probe (v0.3.0 OBS-1)."""

from __future__ import annotations

from pipeflow_mcp.tools.health import health


def test_health_deep_probe_ok_true(tmp_db: str) -> None:
    """deep=True with a working DB returns deep_probe_ok=True."""
    result = health(db_path=tmp_db, deep=True)
    assert result["db_connected"] is True
    assert result["deep_probe_ok"] is True


def test_health_deep_false_omits_probe(tmp_db: str) -> None:
    """deep=False leaves deep_probe_ok as None."""
    result = health(db_path=tmp_db, deep=False)
    assert result["db_connected"] is True
    assert result["deep_probe_ok"] is None


def test_health_deep_probe_rolls_back(tmp_db: str) -> None:
    """Deep probe must NOT leave _health_probe table behind."""
    import sqlite3

    # Run deep probe
    result = health(db_path=tmp_db, deep=True)
    assert result["deep_probe_ok"] is True

    # Verify _health_probe table does not exist
    conn = sqlite3.connect(tmp_db)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='_health_probe'"
        )
        assert cursor.fetchone() is None, "_health_probe table must not persist"
    finally:
        conn.close()


def test_health_deep_when_db_connected_false(tmp_db: str) -> None:
    """deep=True but db_connected=False results in deep_probe_ok=None."""
    result = health(db_path="/nonexistent/path/db.sqlite", deep=True)
    assert result["db_connected"] is False
    assert result["deep_probe_ok"] is None

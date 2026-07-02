"""Health tool wrapper (harden-pipeflow-operations, 16th tool)."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from pipeflow_mcp.tools._errors import resolve_db_path
from pipeflow_mcp.views.health import HealthView

logger = logging.getLogger(__name__)

# Uptime reference set by server.py's lifespan startup hook.
_start_time: float = 0.0


def set_start_time(t: float) -> None:
    global _start_time
    _start_time = t


def health(db_path: str | None = None, *, deep: bool = False) -> dict[str, Any]:
    """Return liveness + readiness + uptime for the server process.

    The lightweight check uses ``PRAGMA user_version`` — a cheap, read-only
    query that bypasses the shutdown gate (no ``transaction()`` needed).

    When ``deep=True``, additionally performs a transactional write probe:
    ``BEGIN IMMEDIATE → CREATE TABLE _health_probe → INSERT → ROLLBACK``.
    The probe table never persists — SQLite supports DDL in transactions
    and ROLLBACK undoes everything. The deep probe verifies that the DB
    is truly writable (not just readable), which catches disk-full and
    WAL-locked-by-zombie-writer conditions that PRAGMA would miss.
    """
    from pipeflow_mcp.storage import db as _db

    logger.info("tool_call", extra={"tool": "pipeflow_health"})

    db_connected = False
    try:
        conn = _db.connect(resolve_db_path(db_path))
        try:
            conn.execute("PRAGMA user_version")
            db_connected = True
        finally:
            conn.close()
    except Exception:
        db_connected = False

    deep_probe_ok: bool | None = None
    if deep and db_connected:
        try:
            conn = _db.connect(resolve_db_path(db_path))
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "CREATE TABLE _health_probe (checked_at TEXT)"
                )
                conn.execute(
                    "INSERT INTO _health_probe (checked_at) VALUES (?)",
                    (datetime.now(UTC).isoformat(),),
                )
                conn.execute("ROLLBACK")
                deep_probe_ok = True
            finally:
                conn.close()
        except Exception:
            deep_probe_ok = False

    return HealthView(
        status="shutting_down" if _db._shutting_down.is_set() else "ok",
        db_connected=db_connected,
        tool_count=16,
        uptime_seconds=round(time.monotonic() - _start_time, 3) if _start_time else 0.0,
        deep_probe_ok=deep_probe_ok,
    ).model_dump(mode="json")

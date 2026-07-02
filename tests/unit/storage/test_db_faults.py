"""Unit tests: SQLite fault classification (harden-pipeflow-operations)."""

from __future__ import annotations

import sqlite3

import pytest

from pipeflow_mcp.errors import DatabaseBusy, DatabaseCorrupt, DiskFull
from pipeflow_mcp.storage.db import transaction


def _fake_operational_error(code: int) -> sqlite3.OperationalError:
    err = sqlite3.OperationalError()
    # Attach the sqlite error code (normally set by the sqlite3 C lib).
    err.sqlite_errorcode = code
    return err


def test_sqlite_full_raises_disk_full(monkeypatch: pytest.MonkeyPatch, tmp_db: str) -> None:
    def explode(*_args, **_kwargs):
        raise _fake_operational_error(sqlite3.SQLITE_FULL)

    monkeypatch.setattr("pipeflow_mcp.storage.db._try_begin_immediate", explode)
    with pytest.raises(DiskFull) as exc, transaction(tmp_db):
        pass
    assert "disk is full" in str(exc.value).lower()


def test_sqlite_corrupt_raises_database_corrupt(
    monkeypatch: pytest.MonkeyPatch, tmp_db: str
) -> None:
    def explode(*_args, **_kwargs):
        raise _fake_operational_error(sqlite3.SQLITE_CORRUPT)

    monkeypatch.setattr("pipeflow_mcp.storage.db._try_begin_immediate", explode)
    with pytest.raises(DatabaseCorrupt) as exc, transaction(tmp_db):
        pass
    assert "corrupt" in str(exc.value).lower()


def test_sqlite_busy_still_retried(monkeypatch: pytest.MonkeyPatch, tmp_db: str) -> None:
    """SQLITE_BUSY with error-code path still retries and raises DatabaseBusy."""
    call_count = [0]

    def busy_or_ok(*_args, **_kwargs):
        call_count[0] += 1
        if call_count[0] < 10:
            raise _fake_operational_error(sqlite3.SQLITE_BUSY)

    monkeypatch.setattr("pipeflow_mcp.storage.db._try_begin_immediate", busy_or_ok)
    # After 3 attempts, it should raise DatabaseBusy.
    with pytest.raises(DatabaseBusy), transaction(tmp_db):
        pass

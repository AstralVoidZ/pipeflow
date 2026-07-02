"""Unit tests: shutdown gate (harden-pipeflow-operations)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import ShuttingDown
from pipeflow_mcp.storage import db as _db
from pipeflow_mcp.storage.db import transaction


def test_shutting_down_flag_rejects_new_transaction(tmp_db: str) -> None:
    _db._shutting_down.set()
    try:
        with pytest.raises(ShuttingDown), transaction(tmp_db):
            pass
    finally:
        _db._shutting_down.clear()


def test_transaction_allowed_when_flag_is_not_set(tmp_db: str) -> None:
    assert not _db._shutting_down.is_set()
    with transaction(tmp_db) as conn:
        conn.execute("SELECT 1")
    # After exit, shutdown flag is still unset.
    assert not _db._shutting_down.is_set()

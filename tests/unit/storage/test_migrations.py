"""Migration runner: v1->v2 stub is a no-op; user_version advances; failures roll back."""
from __future__ import annotations

import pytest

from pipeflow_mcp.storage.db import (
    CURRENT_SCHEMA_VERSION,
    connect,
    get_user_version,
    run_migrations,
    set_user_version,
)


def test_run_migrations_is_noop_when_already_at_target(monkeypatch, tmp_path) -> None:
    """run_migrations to current version is a no-op."""
    from pipeflow_mcp.storage.db import init_db

    db_path = str(tmp_path / "noop.db")
    init_db(db_path)
    conn = connect(db_path)
    try:
        before = get_user_version(conn)
        run_migrations(conn, CURRENT_SCHEMA_VERSION)
        after = get_user_version(conn)
        assert before == after == CURRENT_SCHEMA_VERSION
    finally:
        conn.close()


def test_run_migrations_skips_when_already_at_or_above(monkeypatch, tmp_path) -> None:
    from pipeflow_mcp.storage.db import init_db

    db_path = str(tmp_path / "skip.db")
    init_db(db_path)
    conn = connect(db_path)
    try:
        set_user_version(conn, 5)  # simulate "future" version
        run_migrations(conn, 1)
        assert get_user_version(conn) == 5
    finally:
        conn.close()


def test_run_migrations_handles_failure(monkeypatch, tmp_path) -> None:
    """If a migration raises, user_version is left at last good version."""
    from pipeflow_mcp.storage.db import init_db

    db_path = str(tmp_path / "fail.db")
    init_db(db_path)
    conn = connect(db_path)
    try:
        # Roll back to v1 so the v1->v2 migration path is exercised.
        set_user_version(conn, 1)

        def fake_import(name: str):  # type: ignore[no-untyped-def]
            mod = _SimpleFailingMod()
            return mod

        import pipeflow_mcp.storage.db as db_mod

        monkeypatch.setattr(db_mod, "_import_migration", fake_import)
        with pytest.raises(RuntimeError, match="boom"):
            run_migrations(conn, 2)
        assert get_user_version(conn) == 1
    finally:
        conn.close()


class _SimpleFailingMod:
    def migrate(self, _conn):  # type: ignore[no-untyped-def]
        raise RuntimeError("boom")

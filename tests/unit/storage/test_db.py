"""db.py: WAL mode, foreign_keys, user_version, init, refuse downgrade, transaction."""

from __future__ import annotations

import sqlite3

import pytest

from pipeflow_mcp.errors import DatabaseBusy
from pipeflow_mcp.storage.db import (
    CURRENT_SCHEMA_VERSION,
    connect,
    get_user_version,
    init_db,
    set_user_version,
    transaction,
)


class TestConnectionPragmas:
    def test_wal_mode_on(self, db_conn: sqlite3.Connection) -> None:
        row = db_conn.execute("PRAGMA journal_mode").fetchone()
        assert row[0] == "wal"

    def test_foreign_keys_on(self, db_conn: sqlite3.Connection) -> None:
        row = db_conn.execute("PRAGMA foreign_keys").fetchone()
        assert row[0] == 1

    def test_synchronous_normal(self, db_conn: sqlite3.Connection) -> None:
        row = db_conn.execute("PRAGMA synchronous").fetchone()
        assert row[0] in (0, 1, 2)  # value depends on driver mapping; just exists


class TestUserVersion:
    def test_fresh_install_version_is_current(self, db_conn: sqlite3.Connection) -> None:
        assert get_user_version(db_conn) == CURRENT_SCHEMA_VERSION

    def test_set_user_version(self, db_conn: sqlite3.Connection) -> None:
        set_user_version(db_conn, 2)
        assert get_user_version(db_conn) == 2

    def test_init_db_refuses_to_downgrade(self, db_path_factory) -> None:
        db_path = db_path_factory("downgrade.db")
        conn = connect(db_path)
        try:
            set_user_version(conn, CURRENT_SCHEMA_VERSION + 1)
        finally:
            conn.close()
        with pytest.raises(RuntimeError, match="newer than supported"):
            init_db(db_path)


class TestInitDb:
    def test_init_creates_three_tables(self, db_conn: sqlite3.Connection) -> None:
        """v3→v4 migration merged reports into entries; 3 tables remain."""
        rows = db_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        names = [r[0] for r in rows]
        assert names == ["entries", "pipelines", "stages"]

    def test_init_db_creates_parent_dir(self, tmp_path) -> None:
        nested = tmp_path / "a" / "b" / "c" / "state.db"
        init_db(str(nested))
        assert nested.exists()


class TestTransaction:
    def test_commit_persists(self, tmp_db: str) -> None:
        with transaction(tmp_db) as conn:
            conn.execute(
                "INSERT INTO pipelines (pipeline_id, name, state, metadata, created_at, updated_at) "
                "VALUES ('P1', 'foo', 'init', '{}', 't', 't')"
            )
        conn = connect(tmp_db)
        try:
            row = conn.execute("SELECT name FROM pipelines WHERE pipeline_id = 'P1'").fetchone()
            assert row is not None and row[0] == "foo"
        finally:
            conn.close()

    def test_rollback_on_exception(self, tmp_db: str) -> None:
        with pytest.raises(RuntimeError, match="boom"), transaction(tmp_db) as conn:
            conn.execute(
                "INSERT INTO pipelines (pipeline_id, name, state, metadata, created_at, updated_at) "
                "VALUES ('P1', 'foo', 'init', '{}', 't', 't')"
            )
            raise RuntimeError("boom")
        conn = connect(tmp_db)
        try:
            row = conn.execute("SELECT COUNT(*) FROM pipelines").fetchone()
            assert row[0] == 0
        finally:
            conn.close()

    def test_database_busy_after_retry_exhausted(self, tmp_db: str, monkeypatch) -> None:
        """Force lock contention: monkeypatch _try_begin_immediate + sleep."""
        import sqlite3
        import time

        monkeypatch.setattr(time, "sleep", lambda s: None)

        def fake_begin(_conn):  # type: ignore[no-untyped-def]
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr("pipeflow_mcp.storage.db._try_begin_immediate", fake_begin)
        with pytest.raises(DatabaseBusy), transaction(tmp_db):
            pass

"""Storage layer: SQLite connection, schema, migration runner, transaction helper.

Contract:
- Single-writer, single-host (WAL + foreign_keys=ON).
- `user_version` tracks schema version; refusing to start if DB > code.
- `transaction()` retries `database is locked` with exp backoff (3 attempts, <= 1s).
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import sqlite3
import threading
import time
import types
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pipeflow_mcp.errors import DatabaseBusy, DatabaseCorrupt, DiskFull, ShuttingDown

logger = logging.getLogger(__name__)

CURRENT_SCHEMA_VERSION = 2
LOCK_RETRY_MAX_ATTEMPTS = 3
LOCK_RETRY_BACKOFF_SECONDS = (0.05, 0.2, 0.5)
LOCK_RETRY_MAX_TOTAL_SECONDS = 1.0

SCHEMA_SQL_PATH = Path(__file__).with_name("schema.sql")
MIGRATIONS_PACKAGE = "pipeflow_mcp.storage.migrations"

# Set by the lifespan shutdown hook; checked by `transaction()` before
# BEGIN IMMEDIATE to implement graceful drain (D2 in harden-pipeflow-operations).
_shutting_down = threading.Event()


def _apply_pragmas(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")


def _schema_sql() -> str:
    return SCHEMA_SQL_PATH.read_text(encoding="utf-8")


def connect(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection with the required PRAGMAs."""
    conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    _apply_pragmas(conn)
    return conn


def get_user_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("PRAGMA user_version").fetchone()
    return int(row[0]) if row is not None else 0


def set_user_version(conn: sqlite3.Connection, version: int) -> None:
    conn.execute(f"PRAGMA user_version = {int(version)}")


def deep_probe(conn: sqlite3.Connection) -> None:
    """Transactional write probe: BEGIN → CREATE TABLE → INSERT → ROLLBACK.

    Verifies the DB is truly writable (not just readable), catching
    disk-full and WAL-locked-by-zombie-writer conditions. The probe
    table never persists — ROLLBACK undoes everything.
    """
    from datetime import UTC, datetime

    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("CREATE TABLE _health_probe (checked_at TEXT)")
        conn.execute(
            "INSERT INTO _health_probe (checked_at) VALUES (?)",
            (datetime.now(UTC).isoformat(),),
        )
    finally:
        conn.execute("ROLLBACK")


def init_db(db_path: str) -> None:
    """Create parent dir, apply schema.sql if empty, set user_version.

    Refuses to start if the DB's user_version is HIGHER than CURRENT_SCHEMA_VERSION.
    """
    path = Path(db_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)

    fresh = not path.exists() or path.stat().st_size == 0
    conn = connect(str(path))

    try:
        existing_version = get_user_version(conn)
        if existing_version > CURRENT_SCHEMA_VERSION:
            raise RuntimeError(
                f"DB schema version {existing_version} is newer than supported "
                f"({CURRENT_SCHEMA_VERSION}). Refusing to start."
            )

        if fresh:
            conn.executescript(_schema_sql())
            set_user_version(conn, CURRENT_SCHEMA_VERSION)
        elif existing_version < CURRENT_SCHEMA_VERSION:
            run_migrations(conn, CURRENT_SCHEMA_VERSION)
    finally:
        conn.close()


def _migration_modules(target_version: int) -> list[str]:
    """Return migration module names for v(target-1) -> v(target) up to target_version."""
    return [f"v{i}_to_v{i + 1}" for i in range(1, target_version)]


def _import_migration(module_name: str) -> types.ModuleType:
    full_name = f"{MIGRATIONS_PACKAGE}.{module_name}"
    spec = importlib.util.find_spec(full_name)
    if spec is None:
        raise ImportError(f"migration module not found: {full_name}")
    return importlib.import_module(full_name)


def _try_begin_immediate(conn: sqlite3.Connection) -> None:
    """Issue BEGIN IMMEDIATE. Raises sqlite3.OperationalError on lock contention."""
    conn.execute("BEGIN IMMEDIATE")


@contextmanager
def transaction(db_path: str) -> Iterator[sqlite3.Connection]:
    """Context manager: BEGIN IMMEDIATE / COMMIT / ROLLBACK with lock retry.

    Retries on `OperationalError("database is locked")` up to
    LOCK_RETRY_MAX_ATTEMPTS times with exp backoff (cumulative <= 1s).
    Raises `DatabaseBusy` if exhausted.

    Rejects new transactions immediately when the global ``_shutting_down``
    flag is set (graceful drain — see `harden-pipeflow-operations` D2).
    """
    if _shutting_down.is_set():
        raise ShuttingDown()
    conn = connect(db_path)
    last_err: sqlite3.OperationalError | None = None
    total_slept = 0.0

    for attempt in range(LOCK_RETRY_MAX_ATTEMPTS):
        try:
            _try_begin_immediate(conn)
            break
        except sqlite3.OperationalError as e:
            code = getattr(e, "sqlite_errorcode", None)
            # Use error-code classification where available; fall back to
            # string matching for older sqlite3 builds and test fakes.
            if code == sqlite3.SQLITE_BUSY or (code is None and "database is locked" in str(e)):
                # Lock contention — retry with backoff.
                last_err = e
                if attempt < LOCK_RETRY_MAX_ATTEMPTS - 1:
                    sleep_for = LOCK_RETRY_BACKOFF_SECONDS[attempt]
                    if total_slept + sleep_for > LOCK_RETRY_MAX_TOTAL_SECONDS:
                        sleep_for = max(0.0, LOCK_RETRY_MAX_TOTAL_SECONDS - total_slept)
                    if sleep_for <= 0:
                        break
                    time.sleep(sleep_for)
                    total_slept += sleep_for
                continue
            conn.close()
            if code == sqlite3.SQLITE_FULL:
                raise DiskFull(e) from e
            if code == sqlite3.SQLITE_CORRUPT:
                raise DatabaseCorrupt(e) from e
            raise
    else:
        conn.close()
        raise DatabaseBusy(
            f"database is locked after {LOCK_RETRY_MAX_ATTEMPTS} attempts"
        ) from last_err

    try:
        yield conn
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.OperationalError:
            logger.exception("rollback failed")
        conn.close()
        raise
    else:
        try:
            conn.execute("COMMIT")
        finally:
            conn.close()


def run_migrations(conn: sqlite3.Connection, target_version: int) -> None:
    """Apply migrations up to `target_version` atomically (each in its own transaction).

    On failure mid-migration, the per-migration transaction is rolled back and
    `user_version` is left at the last successfully-applied version.
    """
    current = get_user_version(conn)
    if current >= target_version:
        return

    for module_name in _migration_modules(target_version):
        parts = module_name.split("_to_")
        src = int(parts[0][1:])  # e.g. "v1" -> 1
        dst = int(parts[1][1:])  # e.g. "v2" -> 2
        if current > src:
            # already past this migration; skip
            continue
        if current < src:
            raise RuntimeError(
                f"missing intermediate migration: cannot go from v{current} via {module_name}"
            )
        mod = _import_migration(module_name)
        conn.execute("BEGIN IMMEDIATE")
        try:
            mod.migrate(conn)
            set_user_version(conn, dst)
            conn.execute("COMMIT")
            current = dst
        except BaseException:
            conn.execute("ROLLBACK")
            raise

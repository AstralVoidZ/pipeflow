"""Sandbox lifecycle management for e2e tests.

Creates isolated per-run directories with environment variables set,
and cleans up old sandboxes automatically.
"""

from __future__ import annotations

import atexit
import contextlib
import os
import shutil
import time
from pathlib import Path


def create_sandbox(
    base_dir: Path,
    task_name: str,
    *,
    run_id: str | None = None,
    max_age_days: int = 7,
) -> Path:
    """Create a timestamped sandbox directory and set env vars.

    Returns the sandbox path.  Environment variables PIPEFLOW_DB_PATH,
    PIPEFLOW_EXPORT_DIR, and PIPEFLOW_LOG_LEVEL are set for the current
    process.  Old sandboxes (>max_age_days) are cleaned up.
    """
    if run_id is None:
        run_id = time.strftime("%Y%m%dT%H%M%S")

    sandbox = base_dir / f"{run_id}-{task_name}"
    sandbox.mkdir(parents=True, exist_ok=True)

    export_dir = sandbox / "exports"
    results_dir = sandbox / "results"
    export_dir.mkdir(exist_ok=True)
    results_dir.mkdir(exist_ok=True)

    db_path = f"/tmp/pipeflow-e2e-{task_name}-{run_id}.db"

    os.environ["PIPEFLOW_DB_PATH"] = db_path
    os.environ["PIPEFLOW_EXPORT_DIR"] = str(export_dir.resolve())
    os.environ["PIPEFLOW_LOG_LEVEL"] = "WARNING"

    atexit.register(_cleanup_db, db_path)
    _clean_old_sandboxes(base_dir, max_age_days)

    return sandbox


def _cleanup_db(db_path: str) -> None:
    """Remove the temporary DB file on exit."""
    with contextlib.suppress(OSError):
        os.unlink(db_path)


def _clean_old_sandboxes(base_dir: Path, max_age_days: int) -> None:
    """Remove sandbox directories older than max_age_days."""
    if not base_dir.exists():
        return
    cutoff = time.time() - max_age_days * 86400
    for entry in base_dir.iterdir():
        if entry.is_dir() and entry.stat().st_mtime < cutoff:
            shutil.rmtree(entry, ignore_errors=True)

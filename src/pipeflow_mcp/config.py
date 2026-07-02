"""Environment configuration + logging setup (stderr only)."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

LOGGER_NAME = "pipeflow_mcp"
DEFAULT_DB_PATH = "~/.pipeflow_mcp/state.db"
DEFAULT_EXPORT_DIR = "~/.pipeflow_mcp/exports"
DEFAULT_LOG_LEVEL = "INFO"


DEFAULT_MODULES = "validate,policy,report,view"
DEFAULT_RATE_LIMIT = "60"


def db_path() -> str:
    raw = os.environ.get("PIPEFLOW_DB_PATH", DEFAULT_DB_PATH)
    return str(Path(raw).expanduser())


def export_dir() -> str:
    raw = os.environ.get("PIPEFLOW_EXPORT_DIR", DEFAULT_EXPORT_DIR)
    return str(Path(raw).expanduser())


def enabled_modules() -> list[str]:
    """Return the list of module names to enable at startup.

    Controlled by ``PIPEFLOW_MODULES`` — a comma-separated list of module
    names (e.g. ``"validate"``). Empty string (default) disables all modules,
    preserving v0.3.0 behaviour exactly.
    """
    raw = os.environ.get("PIPEFLOW_MODULES", DEFAULT_MODULES)
    if not raw.strip():
        return []
    return [m.strip() for m in raw.split(",") if m.strip()]


def log_level() -> str:
    return os.environ.get("PIPEFLOW_LOG_LEVEL", DEFAULT_LOG_LEVEL).upper()


def log_format() -> str:
    """Return the requested log format.

    ``"json"`` when ``PIPEFLOW_LOG_FORMAT=json``, else ``"text"``.
    """
    return os.environ.get("PIPEFLOW_LOG_FORMAT", "text").lower()


def rate_limit() -> int:
    """Return the per-tool rate limit in calls-per-minute.

    Controlled by ``PIPEFLOW_RATE_LIMIT``.  Set to ``0`` to disable.
    Default: 60.
    """
    raw = os.environ.get("PIPEFLOW_RATE_LIMIT", DEFAULT_RATE_LIMIT)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(DEFAULT_RATE_LIMIT)


KNOWN_MODULES = frozenset({"validate", "policy", "report", "view"})


def validate_config() -> None:
    """Validate all environment variables at startup.

    Collects all errors before raising, so the operator sees the full
    picture in one round-trip.  Raises ``RuntimeError`` on any failure.
    """
    errors: list[str] = []

    # --- PIPEFLOW_MODULES ---
    raw_modules = os.environ.get("PIPEFLOW_MODULES", DEFAULT_MODULES)
    if raw_modules.strip():
        names = [m.strip() for m in raw_modules.split(",") if m.strip()]
        seen: set[str] = set()
        for name in names:
            if name in seen:
                errors.append(f"PIPEFLOW_MODULES: duplicate module {name!r}")
            elif name not in KNOWN_MODULES:
                errors.append(
                    f"PIPEFLOW_MODULES: unknown module {name!r} "
                    f"(known: {sorted(KNOWN_MODULES)})"
                )
            seen.add(name)

    # --- PIPEFLOW_LOG_LEVEL ---
    raw_level = os.environ.get("PIPEFLOW_LOG_LEVEL", DEFAULT_LOG_LEVEL).upper()
    if raw_level not in logging._nameToLevel:
        errors.append(
            f"PIPEFLOW_LOG_LEVEL: {raw_level!r} is not a valid Python log level "
            f"(DEBUG, INFO, WARNING, ERROR, CRITICAL)"
        )

    # --- PIPEFLOW_LOG_FORMAT ---
    raw_fmt = os.environ.get("PIPEFLOW_LOG_FORMAT", "text").lower()
    if raw_fmt not in ("text", "json"):
        errors.append(
            f"PIPEFLOW_LOG_FORMAT: {raw_fmt!r} is not valid (must be 'text' or 'json')"
        )

    # --- PIPEFLOW_RATE_LIMIT ---
    raw_rate = os.environ.get("PIPEFLOW_RATE_LIMIT", DEFAULT_RATE_LIMIT)
    try:
        rate_val = int(raw_rate)
        if rate_val < 0:
            errors.append(
                f"PIPEFLOW_RATE_LIMIT: {rate_val} is negative (must be >= 0)"
            )
    except (TypeError, ValueError):
        errors.append(
            f"PIPEFLOW_RATE_LIMIT: {raw_rate!r} is not a valid integer"
        )

    # --- PIPEFLOW_DB_PATH ---
    db_p = Path(os.environ.get("PIPEFLOW_DB_PATH", DEFAULT_DB_PATH)).expanduser()
    try:
        db_p.parent.mkdir(parents=True, exist_ok=True)
        if not os.access(db_p.parent, os.W_OK):
            errors.append(
                f"PIPEFLOW_DB_PATH parent directory not writable: {db_p.parent}"
            )
    except (OSError, PermissionError) as exc:
        errors.append(f"PIPEFLOW_DB_PATH: {exc}")

    # --- PIPEFLOW_EXPORT_DIR ---
    export_p = Path(os.environ.get("PIPEFLOW_EXPORT_DIR", DEFAULT_EXPORT_DIR)).expanduser()
    try:
        export_p.mkdir(parents=True, exist_ok=True)
        if not os.access(export_p, os.W_OK):
            errors.append(
                f"PIPEFLOW_EXPORT_DIR not writable: {export_p}"
            )
    except (OSError, PermissionError) as exc:
        errors.append(f"PIPEFLOW_EXPORT_DIR: {exc}")

    if errors:
        raise RuntimeError(
            "configuration validation failed:\n  " + "\n  ".join(errors)
        )


def configure_logging() -> None:
    """Configure root logger to write to stderr only (stdout reserved for JSON-RPC).

    Per父 change §6.17: stdout MUST NOT be used for any logging.

    ``PIPEFLOW_LOG_FORMAT=json`` switches stderr output to one JSON
    object per line.  The default is plain text.
    """
    from pipeflow_mcp.logging import JsonFormatter  # avoid circular import

    level = getattr(logging, log_level(), logging.INFO)
    handler = logging.StreamHandler(stream=sys.stderr)

    if log_format() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
        )

    root = logging.getLogger(LOGGER_NAME)
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False

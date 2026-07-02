"""Stderr-only logging helpers (per父 change §6.17)."""

from __future__ import annotations

import json
import logging
from typing import Any

from pipeflow_mcp.config import LOGGER_NAME
from pipeflow_mcp.middleware import get_request_id

# Attributes of LogRecord that are internal to the logging framework and
# should never appear in JSON output (they're either huge, redundant, or
# hold non-serializable objects like exc_info).
_LOG_RECORD_INTERNAL_ATTRS = frozenset(
    {
        "args",
        "exc_info",
        "exc_text",
        "stack_info",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "process",
        "processName",
        "module",
        "funcName",
        "filename",
        "lineno",
        "pathname",
        "getMessage",
        "taskName",
    }
)


class JsonFormatter(logging.Formatter):
    """Formats each log record as a single JSON object per line.

    When ``PIPEFLOW_LOG_FORMAT=json``, every stderr line is a valid JSON
    dict with ``timestamp``, ``level``, ``logger``, ``message``, plus any
    keys passed via ``extra=`` on the log call.
    """

    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Extra fields injected via `extra=` on the log call appear as
        # attributes on the record.
        for key in dir(record):
            if key in _LOG_RECORD_INTERNAL_ATTRS or key == "message":
                continue
            if key.startswith("_"):
                continue
            val = getattr(record, key, None)
            if val is None:
                continue
            data[key] = val
        if record.exc_info and record.exc_info[0] is not None:
            data["exception"] = self.formatException(record.exc_info)
        # Inject request_id from middleware context (v0.3.0 OBS-2)
        request_id = get_request_id()
        if request_id != "-":
            data["request_id"] = request_id
        return json.dumps(data, default=str, ensure_ascii=False)


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a logger under the pipeflow_mcp namespace."""
    if name is None:
        return logging.getLogger(LOGGER_NAME)
    return logging.getLogger(f"{LOGGER_NAME}.{name}")

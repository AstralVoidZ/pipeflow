"""Path whitelist validator — inlined from orchestration/path_guard.py (v0.9.0).

This is the view module's own copy.  The core's ``orchestration/path_guard.py``
is retained as the no-module fallback.
"""

from __future__ import annotations

import os
from pathlib import Path

from pipeflow_mcp.config import export_dir
from pipeflow_mcp.errors import InvalidPathError

__all__ = ["validate_export_path"]


def validate_export_path(path: str | os.PathLike[str]) -> str:
    """Return the resolved absolute path inside EXPORT_DIR.

    Raises ``InvalidPathError`` when the path violates any whitelist rule.
    """
    base = Path(export_dir()).resolve()
    raw = Path(path)

    # Rule 1: filename must not start with `.`
    if raw.name.startswith("."):
        raise InvalidPathError(path=str(path), reason="filename starts with '.'")

    # Rule 2: reject raw `..` segments
    parts = raw.parts
    if ".." in parts:
        raise InvalidPathError(path=str(path), reason="path contains '..'")

    # Rule 3: compute final path relative to EXPORT_DIR
    candidate = raw.resolve() if raw.is_absolute() else (base / raw).resolve()

    # Rule 4: candidate must live inside base
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise InvalidPathError(path=str(path), reason="path outside whitelist") from exc

    return str(candidate)

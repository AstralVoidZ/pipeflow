"""Report schema registration helpers.

Consolidates the ``_register_builtins`` autouse fixture that was
copy-pasted across 12+ test files.  Each test file no longer needs its
own autouse fixture — call ``register_all_schemas()`` once, or let the
``tests/integration/conftest.py`` autouse handle it.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from pipeflow_mcp.spec import report_registry

_SCHEMA_DIR = (
    Path(__file__).resolve().parent.parent.parent
    / "src"
    / "pipeflow_mcp"
    / "modules"
    / "report"
    / "schemas"
)


def register_all_schemas(*, reset: bool = True) -> None:
    """Register the 5 built-in report schemas.

    Parameters
    ----------
    reset:
        Whether to call ``_reset_for_testing()`` first (default ``True``).
        Pass ``False`` when the registry is already known clean.
    """
    if reset:
        report_registry._reset_for_testing()
    for p in sorted(_SCHEMA_DIR.glob("*.json")):
        report_registry.register(p.stem, json.loads(p.read_text()))


def reset_report_registry() -> None:
    """Reset the global report registry.  Idempotent."""
    report_registry._reset_for_testing()


@pytest.fixture(autouse=True)
def auto_register_schemas() -> Iterator[None]:
    """Autouse fixture: register built-in schemas before every test,
    clean up after.  Use this in ``conftest.py`` for an entire test
    directory.
    """
    register_all_schemas(reset=True)
    yield
    reset_report_registry()

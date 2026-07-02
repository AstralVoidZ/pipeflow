"""Shared fixtures for MCP stdio wire tests (``tests/e2e/wire/``).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.helpers.report_schemas import register_all_schemas, reset_report_registry


@pytest.fixture(autouse=True)
def _auto_register_schemas() -> Iterator[None]:
    """Register built-in report schemas before every test, clean up after."""
    register_all_schemas(reset=True)
    yield
    reset_report_registry()

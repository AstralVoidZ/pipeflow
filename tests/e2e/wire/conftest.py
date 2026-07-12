"""Shared fixtures for MCP stdio wire tests (``tests/e2e/wire/``).
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.helpers.report_schemas import register_all_schemas, reset_report_registry

# Ensure e2e.shared is importable
_wire_dir = Path(__file__).resolve().parent
_tests_dir = _wire_dir.parent.parent
if str(_tests_dir) not in sys.path:
    sys.path.insert(0, str(_tests_dir))


@pytest.fixture(autouse=True)
def _auto_register_schemas() -> Iterator[None]:
    """Register built-in report schemas before every test, clean up after."""
    register_all_schemas(reset=True)
    yield
    reset_report_registry()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:  # noqa: E402
    """Write a VerdictReport for the wire test session."""
    from e2e.shared.verdict import CheckResult, VerdictReport  # noqa: E402

    results_dir = _wire_dir / "results"
    total = session.testscollected
    passed = session.testscollected - getattr(session, "testsfailed", 0)
    score = round(passed / max(1, total), 2) if total else 0.0
    status = "pass" if exitstatus == 0 else "fail"

    report = VerdictReport(
        layer="wire",
        task_id="all",
        status=status,
        score=score,
        tier1_structural=[
            CheckResult(
                tier="structural",
                check="wire_tests",
                passed=exitstatus == 0,
                detail=f"{passed}/{total} tests passed",
            )
        ],
        metadata={"exitstatus": exitstatus},
    )
    report.write(results_dir / "verdict.json")

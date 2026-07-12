"""Tier 1 + Tier 2 verifiers for agent-driven pipeflow-mcp tests."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any


class Verdict:
    """A single verification check result."""

    __slots__ = ("tier", "check", "passed", "detail", "evidence")

    def __init__(
        self,
        tier: str,
        check: str,
        passed: bool,
        detail: str = "",
        evidence: Any = None,
    ) -> None:
        self.tier = tier
        self.check = check
        self.passed = passed
        self.detail = detail
        self.evidence = evidence

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "check": self.check,
            "passed": self.passed,
            "detail": self.detail,
            "evidence": self.evidence,
        }


# ── Tier 1: Structural Verification ──────────────────────────────────────────


def check_pipeline_created(db_path: str) -> Verdict:
    """Verify at least one pipeline exists in the database."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) FROM pipelines WHERE deleted_at IS NULL").fetchone()
        count = row[0] if row else 0
    finally:
        conn.close()
    return Verdict(
        tier="structural",
        check="pipeline_created",
        passed=count >= 1,
        detail=f"{count} pipeline(s) found",
        evidence={"pipeline_count": count},
    )


def check_all_stages_terminal(db_path: str, pipeline_id: str) -> Verdict:
    """Verify all stages reached a terminal state (succeeded or skipped)."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT name, state FROM stages WHERE pipeline_id=? ORDER BY ordinal",
            (pipeline_id,),
        ).fetchall()
    finally:
        conn.close()

    non_terminal = [(r[0], r[1]) for r in rows if r[1] not in ("succeeded", "skipped")]
    return Verdict(
        tier="structural",
        check="all_stages_terminal",
        passed=len(non_terminal) == 0,
        detail=f"{len(rows)} stages, {len(non_terminal)} non-terminal: {non_terminal}"
        if non_terminal
        else f"All {len(rows)} stages terminal",
        evidence={"stages": [(r[0], r[1]) for r in rows]},
    )


def check_events_complete(db_path: str, pipeline_id: str, stage_count: int) -> Verdict:
    """Verify entries table has expected minimum events (1 CREATE + 2×N TRANSITION)."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM entries WHERE pipeline_id=?",
            (pipeline_id,),
        ).fetchone()
        total = row[0] if row else 0
    finally:
        conn.close()

    min_expected = 1 + stage_count * 2  # CREATE + start+complete for each stage
    return Verdict(
        tier="structural",
        check="events_complete",
        passed=total >= min_expected,
        detail=f"{total} events (min expected: {min_expected})",
        evidence={"event_count": total, "min_expected": min_expected},
    )


def check_reports_submitted(
    db_path: str, pipeline_id: str, expected: dict[str, int]
) -> Verdict:
    """Verify expected reports were submitted per stage."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT report_type, COUNT(*) FROM entries WHERE pipeline_id=? AND entry_type='report' GROUP BY 1",
            (pipeline_id,),
        ).fetchall()
    finally:
        conn.close()

    submitted: dict[str, int] = {r[0]: r[1] for r in rows}
    gaps: dict[str, dict[str, int]] = {}
    for rtype, expected_count in expected.items():
        actual = submitted.get(rtype, 0)
        if actual < expected_count:
            gaps[rtype] = {"expected": expected_count, "submitted": actual}

    return Verdict(
        tier="structural",
        check="reports_submitted",
        passed=len(gaps) == 0,
        detail=f"Report gaps: {gaps}" if gaps else "All expected reports submitted",
        evidence={"submitted": submitted, "expected": expected, "gaps": gaps},
    )


# ── Tier 2: Output Verification ──────────────────────────────────────────────


def check_tests_pass(test_files: list[str], project_root: Path) -> Verdict:
    """Verify that specified test files pass with pytest."""
    if not test_files:
        return Verdict(tier="output", check="tests_pass", passed=True, detail="No test files to check")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short", *test_files],
        capture_output=True,
        text=True,
        cwd=str(project_root),
    )
    passed = result.returncode == 0
    return Verdict(
        tier="output",
        check="tests_pass",
        passed=passed,
        detail=result.stdout.split("\n")[-2] if result.stdout else result.stderr,
        evidence={"exit_code": result.returncode, "stdout": result.stdout},
    )


def check_tests_created(expected_files: list[str], project_root: Path) -> Verdict:
    """Verify that expected test files were created."""
    missing = [f for f in expected_files if not (project_root / f).exists()]
    return Verdict(
        tier="output",
        check="tests_created",
        passed=len(missing) == 0,
        detail=f"Missing: {missing}" if missing else f"All {len(expected_files)} files exist",
        evidence={"missing": missing, "expected": expected_files},
    )


def check_ruff_violations_reduced(
    rule: str,
    before: int,
    after: int | None = None,
    project_root: Path | None = None,
) -> Verdict:
    """Verify ruff rule violations were reduced.  If `after` is None, counts from current state."""
    project_root = project_root or Path.cwd()
    if after is None:
        result = subprocess.run(
            [sys.executable, "-m", "ruff", "check", "--select", rule, "--statistics", "src/pipeflow_mcp/"],
            capture_output=True, text=True,
            cwd=str(project_root),
        )
        after = result.returncode if result.returncode else 0
    return Verdict(
        tier="output",
        check="ruff_violations_reduced",
        passed=after < before,
        detail=f"Violations: {before} → {after}",
        evidence={"rule": rule, "before": before, "after": after},
    )


def check_ruff_format_clean(project_root: Path | None = None) -> Verdict:
    """Verify ruff format --check passes."""
    project_root = project_root or Path.cwd()
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "src/pipeflow_mcp/", "tests/"],
        capture_output=True, text=True,
        cwd=str(project_root),
    )
    passed = result.returncode == 0
    return Verdict(
        tier="output",
        check="ruff_format_clean",
        passed=passed,
        detail="Format clean" if passed else "Format violations found",
        evidence={"exit_code": result.returncode},
    )

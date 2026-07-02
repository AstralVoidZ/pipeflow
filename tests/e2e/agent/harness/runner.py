"""Test harness runner — executes verification after agent completes a pipeline task.

Usage:
    uv run python -m harness.runner --task <name> --db-path <path> [--results-dir <dir>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .verifiers import (
    Verdict,
    check_all_stages_terminal,
    check_events_complete,
    check_pipeline_created,
    check_reports_submitted,
    check_ruff_format_clean,
    check_ruff_violations_reduced,
    check_tests_created,
    check_tests_pass,
)

# Per-task configuration.
TASK_CONFIG: dict[str, dict] = {
    "e2e-fsm-core-verification": {
        "stage_count": 8,
        "expected_reports": {
            "decision": 5,
            "reflection": 2,
        },
        "expected_test_files": [],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "e2e-decision-support-verification": {
        "stage_count": 6,
        "expected_reports": {
            "decision": 1,
            "metric_report": 2,
            "reflection": 2,
            "deliverable": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": [],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "e2e-failure-recovery-verification": {
        "stage_count": 8,
        "expected_reports": {
            "decision": 4,
            "reflection": 4,
        },
        "expected_test_files": [],
        "ruff_rule": None,
    },
    "coverage-config": {
        "stage_count": 1,
        "expected_reports": {"decision": 1, "metric_report": 1, "deliverable": 1},
        "expected_test_files": ["tests/unit/test_config.py"],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "coverage-models": {
        "stage_count": 3,
        "expected_reports": {
            "decision": 2,
            "deliverable": 3,
            "reflection": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": [
            "tests/unit/models/test_annotation.py",
            "tests/unit/models/test_report.py",
            "tests/unit/models/test_stage.py",
        ],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "e2e-protocol-compliance-verification": {
        "stage_count": 7,
        "expected_reports": {
            "decision": 4,
            "reflection": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": [],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "lint-naming": {
        "stage_count": 4,
        "expected_reports": {
            "decision": 1,
            "metric_report": 2,
            "reflection": 1,
            "deliverable": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": [],
        "ruff_rule": "N",
        "ruff_before": None,  # unknown before agent runs — check reduction only
    },
    "e2e-realworld-sdlc-verification": {
        "stage_count": 7,
        "expected_reports": {
            "decision": 3,
            "metric_report": 7,
            "reflection": 3,
            "deliverable": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": [],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "e2e-swe-e1-pagination-page-tests": {
        "stage_count": 3,
        "expected_reports": {
            "decision": 1,
            "metric_report": 2,
            "deliverable": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": ["tests/unit/pagination/test_page.py"],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "e2e-swe-m1-fix-skip-docs": {
        "stage_count": 4,
        "expected_reports": {
            "decision": 2,
            "metric_report": 2,
            "deliverable": 1,
            "reflection": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": [],
        "ruff_rule": None,
        "ruff_before": None,
    },
    "e2e-swe-h1-cursor-tests": {
        "stage_count": 6,
        "expected_reports": {
            "decision": 2,
            "metric_report": 5,
            "deliverable": 1,
            "iteration_summary": 1,
        },
        "expected_test_files": ["tests/unit/pagination/test_cursor.py"],
        "ruff_rule": None,
        "ruff_before": None,
    },
}


def _pipeline_id_from_db(db_path: str) -> str | None:
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        # Pick the pipeline with the most stages — that's the main task pipeline
        row = conn.execute(
            """
            SELECT p.pipeline_id
            FROM pipelines p
            JOIN stages s ON s.pipeline_id = p.pipeline_id
            WHERE p.deleted_at IS NULL
            GROUP BY p.pipeline_id
            ORDER BY COUNT(s.stage_id) DESC, p.created_at ASC
            LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def _score(verdicts: list[Verdict]) -> dict:
    tiers = {"structural": 0, "output": 0, "process": 0}
    for v in verdicts:
        if v.passed:
            tiers[v.tier] += 1
    total = sum(tiers.values())
    return {
        "by_tier": tiers,
        "total_passed": total,
        "total_checks": len(verdicts),
        "score": round(total / max(1, len(verdicts)), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="pipeflow-mcp agent test verifier")
    parser.add_argument("--task", required=True, help="Task name (e.g. coverage-config)")
    parser.add_argument("--db-path", default=None, help="SQLite DB path (default: PIPEFLOW_DB_PATH env)")
    parser.add_argument("--results-dir", default=None, help="Directory to write verdict.json")
    parser.add_argument("--project-root", default=".", help="Project root for resolving relative file paths in verifiers")
    args = parser.parse_args()

    db_path = args.db_path or os.environ.get("PIPEFLOW_DB_PATH", "")
    if not db_path or not Path(db_path).exists():
        print(f"DB not found: {db_path}", file=sys.stderr)
        sys.exit(1)

    project_root = Path(args.project_root).resolve()

    config = TASK_CONFIG.get(args.task)
    if config is None:
        print(f"Unknown task: {args.task}. Valid: {list(TASK_CONFIG)}", file=sys.stderr)
        sys.exit(1)

    pid = _pipeline_id_from_db(db_path)
    verdicts: list[Verdict] = []

    # Tier 1: Structural
    verdicts.append(check_pipeline_created(db_path))
    if pid:
        verdicts.append(check_all_stages_terminal(db_path, pid))
        verdicts.append(check_events_complete(db_path, pid, config["stage_count"]))
        verdicts.append(check_reports_submitted(db_path, pid, config["expected_reports"]))
    else:
        verdicts.append(Verdict("structural", "pipeline_id", False, "No pipeline found in DB"))

    # Tier 2: Output
    if config["expected_test_files"]:
        verdicts.append(check_tests_created(config["expected_test_files"], project_root))
        verdicts.append(check_tests_pass(config["expected_test_files"], project_root))
    if config.get("ruff_rule"):
        verdicts.append(check_ruff_violations_reduced(config["ruff_rule"], config.get("ruff_before", 9999), project_root=project_root))
        verdicts.append(check_ruff_format_clean(project_root))

    score = _score(verdicts)

    report = {
        "task": args.task,
        "pipeline_id": pid,
        "db_path": db_path,
        "verdicts": [v.to_dict() for v in verdicts],
        "score": score,
    }

    if args.results_dir:
        results_path = Path(args.results_dir) / "verdict.json"
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
        print(f"Verdict written to {results_path}")

    # Print summary
    print(f"\nTask: {args.task}")
    print(f"Pipeline: {pid or 'NOT FOUND'}")
    print(f"Score: {score['score']:.0%} ({score['total_passed']}/{score['total_checks']} passed)")
    for v in verdicts:
        status = "✓" if v.passed else "✗"
        print(f"  {status} [{v.tier}] {v.check}: {v.detail}")


if __name__ == "__main__":
    main()

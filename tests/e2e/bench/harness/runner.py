"""Bench harness runner — executes verification after opencode agent completes a task.

Usage:
    uv run python -m harness.runner --task-yaml <path> --db-path <path> [--results-dir <dir>]

Reuses the agent harness verifiers (Tier 1 structural + Tier 2 output)
and adds bench-specific Tier 3 self-evaluation extraction.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any

# Ensure e2e.shared and e2e.agent.harness are importable
_harness_dir = Path(__file__).resolve().parent
_e2e_dir = _harness_dir.parent.parent
_tests_dir = _e2e_dir.parent
if str(_tests_dir) not in sys.path:
    sys.path.insert(0, str(_tests_dir))

from e2e.agent.harness.verifiers import (  # noqa: E402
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
from e2e.bench.harness.self_eval import extract_self_eval  # noqa: E402
from e2e.shared.verdict import CheckResult, VerdictReport  # noqa: E402


def load_task_config(yaml_path: Path) -> dict[str, Any]:
    """Extract stage_count and expected_reports from a task YAML file."""
    try:
        import yaml
    except ImportError:
        print("ERROR: pyyaml required for --task-yaml. Install with: pip install pyyaml", file=sys.stderr)
        sys.exit(1)

    data = yaml.safe_load(yaml_path.read_text())
    if not isinstance(data, dict):
        print(f"Invalid task YAML: top-level must be a mapping, got {type(data).__name__}", file=sys.stderr)
        sys.exit(1)

    stages = data.get("stages", [])
    expected_reports: dict[str, int] = {}
    for stage in stages:
        for rtype, count in stage.get("expected_reports", {}).items():
            expected_reports[rtype] = expected_reports.get(rtype, 0) + count

    return {
        "stage_count": len(stages),
        "expected_reports": expected_reports,
        "expected_test_files": data.get("expected_test_files", []),
        "ruff_rule": data.get("ruff_rule"),
        "ruff_before": data.get("ruff_before"),
    }


def _pipeline_id_from_db(db_path: str) -> str | None:
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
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


def _verdict_to_check_result(v: Verdict) -> CheckResult:
    return CheckResult(tier=v.tier, check=v.check, passed=v.passed, detail=v.detail, evidence=v.evidence)


def main() -> None:
    parser = argparse.ArgumentParser(description="pipeflow-mcp bench test verifier")
    parser.add_argument("--task-yaml", type=Path, required=True, help="Path to task YAML")
    parser.add_argument("--db-path", default=None, help="SQLite DB path (default: PIPEFLOW_DB_PATH env)")
    parser.add_argument("--results-dir", default=None, help="Directory to write verdict.json")
    parser.add_argument("--project-root", default=".", help="Project root for resolving relative file paths")
    args = parser.parse_args()

    db_path = args.db_path or os.environ.get("PIPEFLOW_DB_PATH", "")
    if not db_path or not Path(db_path).exists():
        print(f"DB not found: {db_path}", file=sys.stderr)
        sys.exit(1)

    project_root = Path(args.project_root).resolve()
    config = load_task_config(args.task_yaml)
    task_name = args.task_yaml.stem

    start_ts = time.monotonic()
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

    # Tier 3: Agent self-evaluation (advisory)
    tier3_self_eval = None
    if pid:
        try:
            tier3_self_eval = extract_self_eval(db_path, pid)
        except Exception as exc:
            print(f"  [tier3] self-eval extraction failed: {exc}", file=sys.stderr)

    elapsed = int(time.monotonic() - start_ts)

    # Build VerdictReport
    tier1 = [_verdict_to_check_result(v) for v in verdicts if v.tier == "structural"]
    tier2 = [_verdict_to_check_result(v) for v in verdicts if v.tier == "output"]
    total_passed = sum(1 for v in verdicts if v.passed)
    score = round(total_passed / max(1, len(verdicts)), 2)
    status = "pass" if score >= 0.8 else "fail"

    report = VerdictReport(
        layer="bench",
        task_id=task_name,
        pipeline_id=pid,
        status=status,
        score=score,
        duration_s=elapsed,
        tier1_structural=tier1,
        tier2_output=tier2,
        tier3_self_eval=tier3_self_eval,
        metadata={"db_path": db_path},
    )

    if args.results_dir:
        results_path = Path(args.results_dir) / "verdict.json"
        report.write(results_path)
        print(f"Verdict written to {results_path}")

    # Print summary
    print(f"\nTask: {task_name}")
    print(f"Pipeline: {pid or 'NOT FOUND'}")
    print(f"Score: {score:.0%} ({total_passed}/{len(verdicts)} passed)")
    for v in verdicts:
        mark = "PASS" if v.passed else "FAIL"
        print(f"  {mark} [{v.tier}] {v.check}: {v.detail}")


if __name__ == "__main__":
    main()

"""Bench evaluation aggregator — reads verdict.json files and produces a summary.

Usage:
    uv run python -m harness.bench_eval <results_dir>
    uv run python -m harness.bench_eval tests/e2e/bench/results/

Scans the directory for verdict.json files, aggregates them using
``e2e.shared.verdict.aggregate_verdicts()``, and writes a summary
to ``bench-summary.json`` in the same directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure e2e.shared is importable
_harness_dir = Path(__file__).resolve().parent
_e2e_dir = _harness_dir.parent.parent
_tests_dir = _e2e_dir.parent
if str(_tests_dir) not in sys.path:
    sys.path.insert(0, str(_tests_dir))


def _load_verdicts(results_dir: Path) -> list:  # noqa: E402
    from e2e.shared.verdict import VerdictReport  # noqa: E402

    reports: list[VerdictReport] = []
    for vpath in sorted(results_dir.rglob("verdict.json")):
        try:
            data = json.loads(vpath.read_text())
            report = VerdictReport(
                layer=data.get("layer", "unknown"),
                task_id=data.get("task_id", vpath.parent.name),
                pipeline_id=data.get("pipeline_id"),
                status=data.get("status", "fail"),
                score=data.get("score", 0.0),
                duration_s=data.get("duration_s", 0),
                metadata=data.get("metadata", {}),
            )
            reports.append(report)
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            print(f"WARNING: skipping {vpath}: {exc}", file=sys.stderr)
    return reports


def main() -> None:
    from e2e.shared.verdict import aggregate_verdicts  # noqa: E402

    parser = argparse.ArgumentParser(description="Aggregate bench verdict.json files into a summary")
    parser.add_argument("results_dir", type=Path, help="Directory containing verdict.json files")
    parser.add_argument("--output", type=Path, default=None, help="Output path (default: <results_dir>/bench-summary.json)")
    args = parser.parse_args()

    if not args.results_dir.is_dir():
        print(f"ERROR: {args.results_dir} is not a directory", file=sys.stderr)
        sys.exit(1)

    verdicts = _load_verdicts(args.results_dir)
    if not verdicts:
        print("No verdict.json files found.", file=sys.stderr)
        sys.exit(1)

    summary = aggregate_verdicts(verdicts)

    # Enrich with per-task details
    task_details: list[dict] = []
    for v in verdicts:
        task_details.append({
            "task_id": v.task_id,
            "layer": v.layer,
            "status": v.status,
            "score": v.score,
            "pipeline_id": v.pipeline_id,
        })
    summary["tasks"] = task_details

    # Self-eval aggregation
    self_evals: list[dict] = []
    for vpath in sorted(args.results_dir.rglob("verdict.json")):
        try:
            data = json.loads(vpath.read_text())
            se = data.get("tier3_self_eval")
            if se and se.get("state_helpfulness") is not None:
                self_evals.append(se)
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

    if self_evals:
        dims = ["state_helpfulness", "fsm_clarity", "transitions_usefulness", "report_value", "error_recovery_ease", "overall_experience"]
        avg_dims: dict[str, float] = {}
        for dim in dims:
            vals = [se[dim] for se in self_evals if se.get(dim) is not None]
            avg_dims[dim] = round(sum(vals) / len(vals), 2) if vals else 0.0
        summary["self_eval_average"] = avg_dims
        summary["self_eval_count"] = len(self_evals)

    output_path = args.output or args.results_dir / "bench-summary.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")

    # Print summary
    print(f"Bench Summary: {summary['passed']}/{summary['total']} passed ({summary['pass_rate']:.0%})")
    print(f"Average score: {summary['average_score']:.2f}")
    if "self_eval_average" in summary:
        print(f"Self-eval ({summary['self_eval_count']} responses):")
        for dim, avg in summary["self_eval_average"].items():
            print(f"  {dim}: {avg:.2f}/5")
    print(f"Written to {output_path}")


if __name__ == "__main__":
    main()

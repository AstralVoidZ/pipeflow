"""Unified verdict schema for all three e2e test layers.

Wire, bench, and agent tests all produce verdict.json files using the
dataclasses defined here.  The schema is intentionally simple — no
Pydantic, no external deps — so it works in any test context.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class CheckResult:
    """A single verification check result."""

    tier: str
    check: str
    passed: bool
    detail: str = ""
    evidence: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "check": self.check,
            "passed": self.passed,
            "detail": self.detail,
            "evidence": self.evidence,
        }


@dataclass
class SelfEvalResult:
    """Agent self-evaluation — extracted from DB annotations."""

    state_helpfulness: int | None = None
    fsm_clarity: int | None = None
    transitions_usefulness: int | None = None
    report_value: int | None = None
    error_recovery_ease: int | None = None
    overall_experience: int | None = None
    feedback: str | None = None
    warning: str | None = None

    @property
    def is_present(self) -> bool:
        return self.state_helpfulness is not None

    @property
    def average_score(self) -> float | None:
        scores = [
            s
            for s in (
                self.state_helpfulness,
                self.fsm_clarity,
                self.transitions_usefulness,
                self.report_value,
                self.error_recovery_ease,
                self.overall_experience,
            )
            if s is not None
        ]
        return round(sum(scores) / len(scores), 2) if scores else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "state_helpfulness": self.state_helpfulness,
            "fsm_clarity": self.fsm_clarity,
            "transitions_usefulness": self.transitions_usefulness,
            "report_value": self.report_value,
            "error_recovery_ease": self.error_recovery_ease,
            "overall_experience": self.overall_experience,
            "feedback": self.feedback,
            "warning": self.warning,
            "average_score": self.average_score,
        }


@dataclass
class VerdictReport:
    """Unified e2e test result — one per task (or one aggregate for wire)."""

    layer: str  # "wire" | "bench" | "agent"
    task_id: str
    pipeline_id: str | None = None
    status: str = "fail"  # "pass" | "fail" | "skip" | "error"
    score: float = 0.0
    duration_s: int = 0
    tier1_structural: list[CheckResult] = field(default_factory=list)
    tier2_output: list[CheckResult] = field(default_factory=list)
    tier3_self_eval: SelfEvalResult | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "layer": self.layer,
            "task_id": self.task_id,
            "pipeline_id": self.pipeline_id,
            "status": self.status,
            "score": self.score,
            "duration_s": self.duration_s,
            "tier1_structural": [c.to_dict() for c in self.tier1_structural],
            "tier2_output": [c.to_dict() for c in self.tier2_output],
            "tier3_self_eval": self.tier3_self_eval.to_dict() if self.tier3_self_eval else None,
            "metadata": self.metadata,
        }

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n")


def aggregate_verdicts(verdicts: list[VerdictReport]) -> dict[str, Any]:
    """Aggregate multiple verdicts into a summary (pass rate, scores by tier)."""
    if not verdicts:
        return {"total": 0, "passed": 0, "pass_rate": 0.0, "by_layer": {}}

    by_layer: dict[str, dict[str, int]] = {}
    for v in verdicts:
        entry = by_layer.setdefault(v.layer, {"total": 0, "passed": 0})
        entry["total"] += 1
        if v.status == "pass":
            entry["passed"] += 1

    total = len(verdicts)
    passed = sum(1 for v in verdicts if v.status == "pass")
    avg_score = round(sum(v.score for v in verdicts) / total, 2) if total else 0.0

    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 2),
        "average_score": avg_score,
        "by_layer": by_layer,
    }

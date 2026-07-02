"""Report dataclass + ReportType literal (v3.2 §3.1, §3.7 alignment).

Report table fields (v3.2 §3.1):
  id, pipeline_id, stage_id, iteration_num, report_type, payload, created_at

Built-in report types (v3.2 §3.7):
  decision, reflection, metric_report, deliverable, iteration_summary
  (NB: `metric_report` not `metric`)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ReportType = Literal[
    "decision",
    "reflection",
    "metric_report",
    "deliverable",
    "iteration_summary",
]

BUILT_IN_REPORT_TYPES: tuple[ReportType, ...] = (
    "decision",
    "reflection",
    "metric_report",
    "deliverable",
    "iteration_summary",
)


@dataclass
class Report:
    report_id: int
    pipeline_id: str
    stage_id: str | None
    iteration_num: int | None
    report_type: str
    payload: dict[str, object]
    created_at: str

    def __post_init__(self) -> None:
        if self.report_id < 0:
            raise ValueError(f"report_id must be >= 0, got {self.report_id}")
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if self.iteration_num is not None and self.iteration_num < 0:
            raise ValueError(f"iteration_num must be >= 0 or NULL, got {self.iteration_num}")
        if not self.report_type:
            raise ValueError("report_type must be non-empty")
        if not self.created_at:
            raise ValueError("created_at must be non-empty")

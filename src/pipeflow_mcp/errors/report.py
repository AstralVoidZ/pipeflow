"""Report-related exceptions (v3.2 §7 alignment).

Hierarchy:
    ReportError (base)
    ├── ReportTypeUnknown
    └── ReportSchemaValidationError
"""

from __future__ import annotations


class ReportError(Exception):
    """Base for all report-related errors."""


class ReportTypeUnknown(ReportError):
    def __init__(self, report_type: str) -> None:
        self.report_type = report_type
        super().__init__(f"unknown report type: {report_type}")


class ReportSchemaValidationError(ReportError):
    """Report payload validation failure (§6.12 step 3)."""

    def __init__(self, report_type: str, errors: list[str]) -> None:
        self.report_type = report_type
        self.errors = errors
        super().__init__(
            f"report {report_type!r} schema validation failed: "
            + ("; ".join(errors) if errors else "unknown")
        )

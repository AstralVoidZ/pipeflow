"""report module — 5 built-in report-type JSON Schema registration (v0.9.0).

When enabled (``PIPEFLOW_MODULES=report``): loads the 5 report-type
JSON Schemas (decision, reflection, metric_report, deliverable,
iteration_summary) into the module's own registry at startup.

v0.9.0: imports from the module-local ``.registry`` instead of
``pipeflow_mcp.spec.report_registry``.  ``spec/report_registry.py``
is now a re-export shim pointing here.

Zero hooks, zero tools, zero migrations.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeflow_mcp.modules.report.registry import register as _register_schema

logger = logging.getLogger(__name__)

_SCHEMA_DIR = Path(__file__).parent / "schemas"


def _load_builtin_schemas() -> None:
    """Load the 5 built-in JSON Schemas into the core registry."""
    count = 0
    for path in sorted(_SCHEMA_DIR.glob("*.json")):
        report_type = path.stem
        _register_schema(report_type, json.loads(path.read_text()))
        count += 1
    logger.info("report module: loaded %d built-in schemas", count)


class ReportModule:
    """report module — loads 5 report-type schemas, zero hooks, zero tools."""

    name = "report"
    version = "1.0.0"

    def register(self, hooks: object) -> None:
        _load_builtin_schemas()


def create() -> ReportModule:
    return ReportModule()

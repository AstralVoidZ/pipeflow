"""Static HTML dashboard renderer (C spec `pipeline-export`).

`render_dashboard(db_path, pipeline_id, output_path, report_types=None)`
reads pipeline + stages + events + reports and produces a single
self-contained HTML file at `output_path` (must pass path_guard).

Jinja2 is configured with `autoescape=True` for XSS protection — never
mark any user-controlled content `safe`. Templates use `{{ }}`
expressions only.

Data loading is delegated to `modules.view.export._dashboard_loader.load_dashboard_data`
(which imports DAO directly — the view module sits outside the 5-layer core).
"""

from __future__ import annotations

import json
import os
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from pipeflow_mcp.modules.view.export._dashboard_loader import load_dashboard_data
from pipeflow_mcp.modules.view.export._path_guard import validate_export_path

__all__ = ["render_dashboard"]

TEMPLATE_DIR = Path(__file__).parent / "templates"


def _build_env() -> Environment:
    """Jinja2 environment with autoescape on + trim/lstrip blocks.

    `select_autoescape` covers .html by default; .j2 / .txt also get
    escaped defensively. Templates are loaded from the package
    `templates/` dir shipped with the wheel.
    """
    return Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "htm", "xml", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _partition_reports(reports: list[Any]) -> dict[str, list[Any]]:
    """Group reports by report_type, preserving submission order."""
    out: dict[str, list[Any]] = defaultdict(list)
    for r in reports:
        out[r.report_type].append(r)
    return out


def _group_by_iteration(reports: list[Any]) -> list[dict[str, Any]]:
    """Group metric_reports by iteration_num for the comparison table."""
    grouped: dict[int | None, list[Any]] = defaultdict(list)
    for r in reports:
        grouped[r.iteration_num].append(r)
    out: list[dict[str, Any]] = []
    for it in sorted(grouped.keys(), key=lambda x: (x is None, x)):
        out.append({"iteration_num": it, "metric_reports": grouped[it]})
    return out


def render_dashboard(
    db_path: str,
    pipeline_id: str,
    output_path: str | os.PathLike[str],
    report_types: list[str] | None = None,
) -> dict[str, Any]:
    """Render the full dashboard for a pipeline.

    Returns:
        {
          "path": "<resolved output path>",
          "size_bytes": int,
          "section_count": int,        # always 7
          "report_count": int,
          "event_count": int,
        }

    Raises:
        PipelineNotFound: when the pipeline is missing or soft-deleted.
        InvalidPathError: when output_path violates the EXPORT_DIR
            whitelist (no `..`, no hidden filename, inside EXPORT_DIR).
    """
    resolved = validate_export_path(output_path)

    data = load_dashboard_data(db_path, pipeline_id, report_types=report_types)
    partitioned = _partition_reports(data.reports)

    env = _build_env()
    base_tmpl = env.get_template("base.html")
    section_tmpls = {
        "pipeline_overview": env.get_template("pipeline_overview.html"),
        "decision_chain": env.get_template("decision_chain.html"),
        "reflection_trace": env.get_template("reflection_trace.html"),
        "iteration_compare": env.get_template("iteration_compare.html"),
        "metric_analysis": env.get_template("metric_analysis.html"),
        "deliverables": env.get_template("deliverables.html"),
        "events_stream": env.get_template("events_stream.html"),
    }

    section_payloads: dict[str, dict[str, Any]] = {
        "pipeline_overview": {
            "stages": [
                {
                    "stage_id": s.stage_id,
                    "name": s.name,
                    "state": s.state.value,
                    "ordinal": s.ordinal,
                    "max_retries": s.max_retries,
                    "time_status": "—",  # placeholder; snapshot not loaded here
                }
                for s in data.stages
            ],
            "metadata": data.pipeline.metadata,
            "metadata_json": json.dumps(data.pipeline.metadata, indent=2, sort_keys=True),
        },
        "decision_chain": {
            "decisions": partitioned.get("decision", []),
        },
        "reflection_trace": {
            "reflections": partitioned.get("reflection", []),
        },
        "iteration_compare": {
            "iteration_groups": _group_by_iteration(partitioned.get("metric_report", [])),
        },
        "metric_analysis": {
            "metrics": partitioned.get("metric_report", []),
        },
        "deliverables": {
            "deliverables": partitioned.get("deliverable", []),
        },
        "events_stream": {
            "events": data.events,
        },
    }

    sections = []
    for key, tmpl in section_tmpls.items():
        sections.append(
            {
                "key": key,
                "title": SECTION_TITLES[key],
                "body": tmpl.render(**section_payloads[key]),
            }
        )

    rendered = base_tmpl.render(
        pipeline={
            "pipeline_id": data.pipeline.pipeline_id,
            "name": data.pipeline.name,
            "state": data.pipeline.state.value,
            "created_at": data.pipeline.created_at,
        },
        exported_at=datetime.now(UTC).isoformat(),
        sections=sections,
        report_count=len(data.reports),
        event_count=len(data.events),
    )

    # Atomic write: temp file in the same directory → os.replace.
    parent = Path(resolved).parent
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".export-", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(rendered)
        os.replace(tmp, resolved)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    size_bytes = os.path.getsize(resolved)
    return {
        "path": resolved,
        "size_bytes": size_bytes,
        "section_count": len(sections),
        "report_count": len(data.reports),
        "event_count": len(data.events),
    }


SECTION_TITLES: dict[str, str] = {
    "pipeline_overview": "Pipeline Overview",
    "decision_chain": "Decision Chain",
    "reflection_trace": "Reflection Trace",
    "iteration_compare": "Iteration Compare",
    "metric_analysis": "Metric Analysis",
    "deliverables": "Deliverables",
    "events_stream": "Events Stream",
}

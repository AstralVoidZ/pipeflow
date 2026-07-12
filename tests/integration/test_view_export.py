"""Integration tests for view module export (v0.7.0)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeflow_mcp.modules.view.export import _do_export
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reports import submit_report
from tests.helpers.report_schemas import register_all_schemas, reset_report_registry


@pytest.fixture(autouse=True)
def _register_schemas() -> None:
    register_all_schemas(reset=True)
    yield
    reset_report_registry()


def test_do_export_renders_html(tmp_db: str, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
    export_dir = tmp_path / "exports"
    export_dir.mkdir()
    monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

    p = create_pipeline(tmp_db, "view-test", [{"name": "s1"}]).pipeline
    submit_report(tmp_db, p.pipeline_id, "decision",
                  {"choice": "A", "rationale": "r", "alternatives": []})

    out_path = str(export_dir / "test-dash.html")
    result = _do_export(pipeline_id=p.pipeline_id, output_path=out_path)

    assert result["path"] == out_path
    assert result["size_bytes"] > 0
    assert result["section_count"] == 7
    assert result["report_count"] >= 1
    assert Path(out_path).read_text().startswith("<!DOCTYPE html>")

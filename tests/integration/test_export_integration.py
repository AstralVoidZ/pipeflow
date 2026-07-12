"""Export integration tests.

Verifies that the HTML dashboard export:
1. Produces an HTML file with pipeline data
2. Includes report sections when report data exists
3. Rejects path traversal attempts (../ in export_dir)
4. Creates the output directory if it does not exist
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeflow_mcp.errors import InvalidPathError, PipelineNotFound
from pipeflow_mcp.modules.view.export import _do_export
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reports import submit_report
from tests.helpers.report_schemas import register_all_schemas, reset_report_registry


@pytest.fixture(autouse=True)
def _register_schemas() -> None:
    register_all_schemas(reset=True)
    yield
    reset_report_registry()


class TestExportProducesHTML:
    """export produces HTML file with pipeline data."""

    def test_export_creates_html_file(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        p = create_pipeline(tmp_db, "export-test", [{"name": "s1"}, {"name": "s2"}]).pipeline

        out_path = str(export_dir / "test-export.html")
        result = _do_export(pipeline_id=p.pipeline_id, output_path=out_path)

        assert result["path"] == out_path
        assert result["size_bytes"] > 0
        assert result["section_count"] == 7
        assert Path(out_path).exists()
        content = Path(out_path).read_text()
        assert content.startswith("<!DOCTYPE html>")
        # Pipeline name should appear in the rendered HTML
        assert "export-test" in content

    def test_export_nonexistent_pipeline_raises(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        with pytest.raises(PipelineNotFound):
            _do_export(pipeline_id="ghost-pipeline", output_path=str(export_dir / "ghost.html"))


class TestExportWithReports:
    """export with report data includes report section."""

    def test_export_includes_report_data(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        p = create_pipeline(
            tmp_db,
            "report-export-test",
            [{"name": "s1"}],
            metadata={"iteration": 1},
        ).pipeline

        # Submit a decision report
        submit_report(
            tmp_db,
            p.pipeline_id,
            "decision",
            {"choice": "Option A", "rationale": "Best option", "alternatives": ["Option B"]},
        )

        out_path = str(export_dir / "with-reports.html")
        result = _do_export(pipeline_id=p.pipeline_id, output_path=out_path)

        assert result["report_count"] >= 1
        content = Path(out_path).read_text()
        # The decision report content should appear in the HTML
        assert "Option A" in content

    def test_export_with_multiple_report_types(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        p = create_pipeline(
            tmp_db,
            "multi-report-test",
            [{"name": "s1"}],
            metadata={"iteration": 1},
        ).pipeline

        submit_report(
            tmp_db, p.pipeline_id, "decision",
            {"choice": "A", "rationale": "r", "alternatives": []},
        )
        submit_report(
            tmp_db, p.pipeline_id, "reflection",
            {"topic": "Performance", "insights": ["Good run"], "action_items": ["Speed up"]},
        )

        out_path = str(export_dir / "multi-reports.html")
        result = _do_export(pipeline_id=p.pipeline_id, output_path=out_path)

        assert result["report_count"] >= 2
        content = Path(out_path).read_text()
        assert "Performance" in content


class TestExportPathTraversal:
    """export path traversal rejection."""

    def test_path_with_dotdot_rejected(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        p = create_pipeline(tmp_db, "traversal-test", [{"name": "s1"}]).pipeline

        # Attempt path traversal with ../
        with pytest.raises(InvalidPathError):
            _do_export(
                pipeline_id=p.pipeline_id,
                output_path=str(export_dir / ".." / "etc" / "passwd"),
            )

    def test_path_outside_export_dir_rejected(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        p = create_pipeline(tmp_db, "outside-test", [{"name": "s1"}]).pipeline

        # Absolute path outside export dir
        with pytest.raises(InvalidPathError):
            _do_export(
                pipeline_id=p.pipeline_id,
                output_path="/tmp/malicious-export.html",
            )

    def test_hidden_filename_rejected(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        export_dir = tmp_path / "exports"
        export_dir.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_dir))

        p = create_pipeline(tmp_db, "hidden-test", [{"name": "s1"}]).pipeline

        # Filename starting with dot
        with pytest.raises(InvalidPathError):
            _do_export(
                pipeline_id=p.pipeline_id,
                output_path=str(export_dir / ".hidden-export.html"),
            )


class TestExportCreatesDirectory:
    """export to non-existent directory creates it."""

    def test_creates_missing_output_directory(self, tmp_db: str, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", tmp_db)
        # Set export dir to a path that exists
        export_base = tmp_path / "exports"
        export_base.mkdir()
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_base))

        p = create_pipeline(tmp_db, "mkdir-test", [{"name": "s1"}]).pipeline

        # Output to a subdirectory that does not exist yet
        out_subdir = export_base / "subdir" / "nested"
        out_path = str(out_subdir / "output.html")

        result = _do_export(pipeline_id=p.pipeline_id, output_path=out_path)

        # The file was created
        assert Path(result["path"]).exists()
        assert Path(result["path"]).read_text().startswith("<!DOCTYPE html>")

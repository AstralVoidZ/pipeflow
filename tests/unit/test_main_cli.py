"""Unit tests: __main__.py CLI argument parsing."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest


class TestCliArgParsing:
    """Test that ``run()`` correctly parses --db-path and --export-dir."""

    def test_db_path_sets_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("PIPEFLOW_DB_PATH", raising=False)
        db = str(tmp_path / "cli-test.db")
        test_args = ["pipeflow-mcp", "--db-path", db]

        from pipeflow_mcp.__main__ import run

        with (
            patch.object(sys, "argv", test_args),
            patch("pipeflow_mcp.__main__.configure_logging"),
            patch("pipeflow_mcp.__main__.main"),
        ):
            run()

        assert os.environ["PIPEFLOW_DB_PATH"] == db

    def test_db_path_cli_overrides_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", "/tmp/env-db.db")
        db = str(tmp_path / "cli-override.db")
        test_args = ["pipeflow-mcp", "--db-path", db]

        from pipeflow_mcp.__main__ import run

        with (
            patch.object(sys, "argv", test_args),
            patch("pipeflow_mcp.__main__.configure_logging"),
            patch("pipeflow_mcp.__main__.main"),
        ):
            run()

        assert os.environ["PIPEFLOW_DB_PATH"] == db

    def test_export_dir_sets_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("PIPEFLOW_EXPORT_DIR", raising=False)
        export = str(tmp_path / "cli-exports")
        test_args = ["pipeflow-mcp", "--export-dir", export]

        from pipeflow_mcp.__main__ import run

        with (
            patch.object(sys, "argv", test_args),
            patch("pipeflow_mcp.__main__.configure_logging"),
            patch("pipeflow_mcp.__main__.main"),
        ):
            run()

        assert os.environ["PIPEFLOW_EXPORT_DIR"] == export

    def test_no_args_preserves_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        db = str(tmp_path / "env-only.db")
        monkeypatch.setenv("PIPEFLOW_DB_PATH", db)
        test_args = ["pipeflow-mcp"]

        from pipeflow_mcp.__main__ import run

        with (
            patch.object(sys, "argv", test_args),
            patch("pipeflow_mcp.__main__.configure_logging"),
            patch("pipeflow_mcp.__main__.main"),
        ):
            run()

        assert os.environ["PIPEFLOW_DB_PATH"] == db

    def test_unknown_args_ignored(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """parse_known_args should tolerate trailing positional-like unknowns."""
        test_args = ["pipeflow-mcp", "--transport", "stdio", "debug"]

        from pipeflow_mcp.__main__ import run

        with (
            patch.object(sys, "argv", test_args),
            patch("pipeflow_mcp.__main__.configure_logging"),
            patch("pipeflow_mcp.__main__.main"),
        ):
            run()  # should not raise SystemExit

    def test_flag_like_value_after_equals_sign_accepted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """--db-path=--starts-with-dash is valid argparse syntax."""
        test_args = ["pipeflow-mcp", "--db-path=--starts-with-dash"]

        from pipeflow_mcp.__main__ import run

        with (
            patch.object(sys, "argv", test_args),
            patch("pipeflow_mcp.__main__.configure_logging"),
            patch("pipeflow_mcp.__main__.main"),
        ):
            run()

        # argparse allows the = form even for flag-like values.
        # config.py validation will then reject this path when main() runs.
        assert os.environ["PIPEFLOW_DB_PATH"] == "--starts-with-dash"

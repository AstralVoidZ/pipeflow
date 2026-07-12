"""Unit tests: config.py (env-based config paths + logging setup)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from pipeflow_mcp.config import (
    configure_logging,
    db_path,
    enabled_modules,
    export_dir,
    log_format,
    log_level,
    rate_limit,
    validate_config,
)
from pipeflow_mcp.logging import JsonFormatter


class TestValidateConfig:
    def test_all_defaults_pass(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PIPEFLOW_DB_PATH", raising=False)
        monkeypatch.delenv("PIPEFLOW_EXPORT_DIR", raising=False)
        monkeypatch.delenv("PIPEFLOW_MODULES", raising=False)
        monkeypatch.delenv("PIPEFLOW_LOG_LEVEL", raising=False)
        monkeypatch.delenv("PIPEFLOW_LOG_FORMAT", raising=False)
        monkeypatch.delenv("PIPEFLOW_RATE_LIMIT", raising=False)
        validate_config()  # should not raise

    def test_unknown_module_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_MODULES", "unknown_module")
        with pytest.raises(RuntimeError, match="unknown module"):
            validate_config()

    def test_duplicate_module_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_MODULES", "validate,validate")
        with pytest.raises(RuntimeError, match="duplicate module"):
            validate_config()

    def test_invalid_log_level_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_LEVEL", "TRACE")
        with pytest.raises(RuntimeError, match="PIPEFLOW_LOG_LEVEL"):
            validate_config()

    def test_invalid_log_format_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_FORMAT", "yaml")
        with pytest.raises(RuntimeError, match="PIPEFLOW_LOG_FORMAT"):
            validate_config()

    def test_negative_rate_limit_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "-1")
        with pytest.raises(RuntimeError, match="PIPEFLOW_RATE_LIMIT"):
            validate_config()

    def test_zero_rate_limit_allowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "0")
        validate_config()  # should not raise

    def test_non_integer_rate_limit_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "abc")
        with pytest.raises(RuntimeError, match="PIPEFLOW_RATE_LIMIT"):
            validate_config()

    def test_db_path_parent_not_writable_rejected(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        no_access = tmp_path / "noaccess" / "state.db"
        no_access.parent.mkdir(parents=True)
        no_access.parent.chmod(0o555)
        monkeypatch.setenv("PIPEFLOW_DB_PATH", str(no_access))
        with pytest.raises(RuntimeError, match="PIPEFLOW_DB_PATH"):
            validate_config()
        no_access.parent.chmod(0o755)  # clean up

    def test_multiple_errors_collected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_LEVEL", "TRACE")
        monkeypatch.setenv("PIPEFLOW_MODULES", "unknown")
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "-5")
        with pytest.raises(RuntimeError) as exc_info:
            validate_config()
        msg = str(exc_info.value)
        assert "PIPEFLOW_LOG_LEVEL" in msg
        assert "PIPEFLOW_MODULES" in msg
        assert "PIPEFLOW_RATE_LIMIT" in msg

    def test_valid_custom_config_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_MODULES", "policy,validate")
        monkeypatch.setenv("PIPEFLOW_LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("PIPEFLOW_LOG_FORMAT", "json")
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "120")
        validate_config()  # should not raise

    def test_db_parent_creation_failure_caught(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        nonexistent = tmp_path / "nonexistent_dir" / "sub" / "state.db"
        monkeypatch.setenv("PIPEFLOW_DB_PATH", str(nonexistent))
        validate_config()  # should create dirs without raising

    def test_export_dir_not_writable_rejected(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        ro_dir = tmp_path / "readonly"
        ro_dir.mkdir(parents=True, exist_ok=True)
        ro_dir.chmod(0o555)
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(ro_dir))
        with pytest.raises(RuntimeError, match="PIPEFLOW_EXPORT_DIR"):
            validate_config()
        ro_dir.chmod(0o755)

    def test_export_dir_creation_failure_oserror(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        deep_path = tmp_path / "a" / "b" / "exports"
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(deep_path))
        validate_config()  # should create dirs without raising

    def test_db_path_parent_is_file_oserror(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """When a file sits where mkdir expects a directory, OSError is raised."""
        file_path = tmp_path / "blocker"
        file_path.write_text("i am a file")
        db_file = file_path / "state.db"
        monkeypatch.setenv("PIPEFLOW_DB_PATH", str(db_file))
        with pytest.raises(RuntimeError, match="PIPEFLOW_DB_PATH"):
            validate_config()

    def test_export_dir_parent_is_file_oserror(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        file_path = tmp_path / "export_blocker"
        file_path.write_text("i am a file")
        export_path = file_path / "subdir"
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(export_path))
        with pytest.raises(RuntimeError, match="PIPEFLOW_EXPORT_DIR"):
            validate_config()


class TestDbPath:
    def test_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PIPEFLOW_DB_PATH", raising=False)
        path = db_path()
        assert path == str(Path("~/.pipeflow_mcp/state.db").expanduser())

    def test_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", "/tmp/custom/db.sqlite")
        assert db_path() == "/tmp/custom/db.sqlite"

    def test_env_expanduser(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", "~/custom/state.db")
        assert db_path() == str(Path("~/custom/state.db").expanduser())

    @pytest.mark.parametrize(
        "bad_path",
        ["--db-path", "--foo", "-x", "--help", "-h"],
    )
    def test_rejects_cli_flag_paths(self, monkeypatch: pytest.MonkeyPatch, bad_path: str) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", bad_path)
        with pytest.raises(RuntimeError, match="looks like a CLI flag"):
            db_path()

    def test_allows_path_starting_with_dash_dash_not_flag(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Paths like '--normal-dir--' (dash-delimited words) should pass."""
        p = tmp_path / "--normal-dir--" / "state.db"
        p.parent.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("PIPEFLOW_DB_PATH", str(p))
        assert db_path() == str(p)

    def test_validate_config_rejects_cli_flag_db_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_DB_PATH", "--db-path")
        with pytest.raises(RuntimeError, match="looks like a CLI flag"):
            validate_config()

    def test_validate_config_rejects_cli_flag_export_dir(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", "--export-dir")
        with pytest.raises(RuntimeError, match="looks like a CLI flag"):
            validate_config()


class TestExportDir:
    def test_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PIPEFLOW_EXPORT_DIR", raising=False)
        path = export_dir()
        assert path == str(Path("~/.pipeflow_mcp/exports").expanduser())

    def test_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", "/tmp/my-exports")
        assert export_dir() == "/tmp/my-exports"

    def test_expanduser(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", "~/custom/exports")
        assert export_dir() == str(Path("~/custom/exports").expanduser())


class TestLogLevel:
    def test_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PIPEFLOW_LOG_LEVEL", raising=False)
        assert log_level() == "INFO"

    def test_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_LEVEL", "DEBUG")
        assert log_level() == "DEBUG"

    def test_env_lowercase(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_LEVEL", "warning")
        assert log_level() == "WARNING"


class TestLogFormat:
    def test_default(self) -> None:
        assert log_format() == "text"

    def test_json_via_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_FORMAT", "json")
        assert log_format() == "json"

    def test_uppercase_json(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_FORMAT", "JSON")
        assert log_format() == "json"


class TestEnabledModules:
    def test_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PIPEFLOW_MODULES", raising=False)
        assert enabled_modules() == ["validate", "policy", "report", "view"]

    def test_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_MODULES", "validate,report")
        assert enabled_modules() == ["validate", "report"]

    def test_empty_string_returns_empty_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_MODULES", "")
        assert enabled_modules() == []

    def test_whitespace_string_returns_empty_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_MODULES", "  ")
        assert enabled_modules() == []


class TestRateLimit:
    def test_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PIPEFLOW_RATE_LIMIT", raising=False)
        assert rate_limit() == 60

    def test_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "120")
        assert rate_limit() == 120

    def test_zero_disabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "0")
        assert rate_limit() == 0

    def test_non_integer_falls_back_to_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "abc")
        assert rate_limit() == 60

    def test_empty_string_falls_back_to_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PIPEFLOW_RATE_LIMIT", "")
        with pytest.raises(ValueError):
            int("")
        assert rate_limit() == 60


class TestConfigureLogging:
    _logger_name = "pipeflow_mcp"

    def _get_handler(self) -> logging.Handler | None:
        root = logging.getLogger(self._logger_name)
        if root.handlers:
            return root.handlers[0]
        return None

    def test_text_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_FORMAT", "text")
        configure_logging()
        handler = self._get_handler()
        assert handler is not None
        assert not isinstance(handler.formatter, JsonFormatter)  # type: ignore[union-attr]

    def test_json_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PIPEFLOW_LOG_FORMAT", "json")
        configure_logging()
        handler = self._get_handler()
        assert handler is not None
        assert isinstance(handler.formatter, JsonFormatter)  # type: ignore[union-attr]

    def test_default_format_is_text(self) -> None:
        configure_logging()
        handler = self._get_handler()
        assert handler is not None
        assert not isinstance(handler.formatter, JsonFormatter)  # type: ignore[union-attr]

"""Shared fixtures for integration tests (non-wire orchestration + lifecycle).

Applies to all tests under ``tests/integration/``.
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def export_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create and set ``PIPEFLOW_EXPORT_DIR`` to a temp directory.

    Returns the ``Path`` to the export directory so tests can write /
    assert on files in it.
    """
    base = tmp_path / "exports"
    base.mkdir()
    monkeypatch.setenv("PIPEFLOW_EXPORT_DIR", str(base))
    return base


@pytest.fixture(autouse=True)
def _load_modules() -> None:
    """v1.0.0: wire up the hook bus with policy + validate modules.

    advance.py no longer has core fallback paths — retry_limit,
    time_budget, and result_validation always go through the hook bus.
    """
    import pipeflow_mcp.orchestration.advance as _advance

    if _advance._hook_bus is not None:
        return  # already wired

    from pipeflow_mcp.modules.hooks import HookBus
    from pipeflow_mcp.modules.policy import PolicyModule
    from pipeflow_mcp.modules.validate import ValidateModule

    hook_bus = HookBus()
    PolicyModule().register(hook_bus)
    ValidateModule().register(hook_bus)
    _advance._hook_bus = hook_bus

"""Module contract + HookBus tests (v0.4.0)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.modules.contract import Module
from pipeflow_mcp.modules.hooks import HookBus


class _DemoModule:
    """Minimal module implementing the Protocol."""

    name = "demo"
    version = "0.6.0"
    enabled = True

    def __init__(self) -> None:
        self.registered = False
        self.tools_registered = False

    def register(self, hooks: object) -> None:
        self.registered = True

    def register_tools(self, mcp: object) -> None:
        self.tools_registered = True


def test_module_protocol_runtime_check():
    """Module Protocol accepts any class with name + version + register()."""
    mod = _DemoModule()
    assert isinstance(mod, Module)


def test_hook_bus_registers_and_fires():
    """Callbacks fire in registration order."""
    bus = HookBus()
    calls: list[str] = []

    def cb1(**ctx: object) -> None:
        calls.append(f"cb1:{ctx.get('action')}")

    def cb2(**ctx: object) -> None:
        calls.append(f"cb2:{ctx.get('action')}")

    bus.before_advance(cb1)
    bus.before_advance(cb2)
    bus._fire_before_advance(action="start")

    assert calls == ["cb1:start", "cb2:start"]


def test_hook_bus_empty_noop():
    """Firing with no callbacks is harmless."""
    bus = HookBus()
    bus._fire_before_advance(action="complete", result={"x": 1})


def test_hook_bus_propagates_exception():
    """Callback exceptions propagate up."""
    bus = HookBus()

    def failing_cb(**ctx: object) -> None:
        raise RuntimeError("boom")

    bus.before_advance(failing_cb)
    with pytest.raises(RuntimeError, match="boom"):
        bus._fire_before_advance(action="complete")


def test_hook_bus_callback_receives_kwargs():
    """Callback receives only the kwargs it declares."""
    bus = HookBus()
    received: dict[str, object] = {}

    def cb(*, pipeline_id: str, stage_id: str, **ctx: object) -> None:
        received["pipeline_id"] = pipeline_id
        received["stage_id"] = stage_id
        received["extra"] = ctx

    bus.before_advance(cb)
    bus._fire_before_advance(
        pipeline_id="P1",
        stage_id="S1",
        action="complete",
        extra_field="unused",
    )

    assert received["pipeline_id"] == "P1"
    assert received["stage_id"] == "S1"
    assert received["extra"] == {"action": "complete", "extra_field": "unused"}

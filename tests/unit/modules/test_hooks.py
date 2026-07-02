"""Unit tests for HookBus after_advance + on_report_submit hooks (v0.9.0 HOOK-1)."""

from __future__ import annotations

from pipeflow_mcp.modules.hooks import HookBus


def test_after_advance_registration_and_fire() -> None:
    """Callback registered via after_advance receives correct kwargs."""
    bus = HookBus()
    fired: list[dict] = []

    def cb(**ctx) -> None:
        fired.append(ctx)

    bus.after_advance(cb)
    bus._fire_after_advance(
        pipeline_id="P1", stage_id="S1", action="complete",
        stage=None, new_state="succeeded", result={"x": 1},
        error=None, reasoning="done",
    )

    assert len(fired) == 1
    assert fired[0]["pipeline_id"] == "P1"
    assert fired[0]["new_state"] == "succeeded"
    assert fired[0]["result"] == {"x": 1}


def test_on_report_submit_registration_and_fire() -> None:
    """Callback registered via on_report_submit receives correct kwargs."""
    bus = HookBus()
    fired: list[dict] = []

    def cb(**ctx) -> None:
        fired.append(ctx)

    bus.on_report_submit(cb)
    bus._fire_on_report_submit(
        pipeline_id="P1", stage_id="S1", report_type="decision",
        report=None,
    )

    assert len(fired) == 1
    assert fired[0]["pipeline_id"] == "P1"
    assert fired[0]["report_type"] == "decision"


def test_after_advance_callback_exception_does_not_propagate() -> None:
    """Exception in after_advance callback is caught and logged, not propagated."""
    bus = HookBus()
    called: list[bool] = []

    def bad_cb(**ctx) -> None:
        called.append(True)
        raise RuntimeError("boom")

    def good_cb(**ctx) -> None:
        called.append(True)

    bus.after_advance(bad_cb)
    bus.after_advance(good_cb)

    # Should not raise — exceptions are caught and logged.
    bus._fire_after_advance(
        pipeline_id="P1", stage_id="S1", action="complete",
        stage=None, new_state="succeeded", result=None, error=None, reasoning=None,
    )
    assert called == [True, True]  # both fired despite first raising


def test_on_report_submit_callback_exception_does_not_propagate() -> None:
    """Exception in on_report_submit callback is caught and logged, not propagated."""
    bus = HookBus()
    called: list[bool] = []

    def bad_cb(**ctx) -> None:
        called.append(True)
        raise RuntimeError("boom")

    bus.on_report_submit(bad_cb)

    bus._fire_on_report_submit(
        pipeline_id="P1", stage_id="S1", report_type="decision", report=None,
    )
    assert called == [True]  # fired despite raising


def test_multiple_callbacks_fire_in_order() -> None:
    """Multiple after_advance callbacks fire in registration order."""
    bus = HookBus()
    order: list[str] = []

    def first(**ctx) -> None:
        order.append("first")

    def second(**ctx) -> None:
        order.append("second")

    bus.after_advance(first)
    bus.after_advance(second)

    bus._fire_after_advance(
        pipeline_id="P1", stage_id="S1", action="complete",
        stage=None, new_state="succeeded", result=None, error=None, reasoning=None,
    )
    assert order == ["first", "second"]


def test_hooks_preserve_before_advance_backward_compat() -> None:
    """before_advance still works exactly as before."""
    bus = HookBus()
    fired: list[dict] = []

    def cb(**ctx) -> None:
        fired.append(ctx)

    bus.before_advance(cb)
    bus._fire_before_advance(conn=None, pipeline_id="P1", stage_id="S1", action="start", stage=None)

    assert len(fired) == 1
    assert fired[0]["pipeline_id"] == "P1"
    assert fired[0]["action"] == "start"

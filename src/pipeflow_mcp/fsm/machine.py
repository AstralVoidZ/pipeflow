"""Stage state machine (v3.2 §2.2 + RFC-004 §6.3): 5 states × 5 actions, 7 valid transitions.

The FSM is implemented via the `transitions` library. The FSM layer is
deliberately pure:
- MUST NOT import `pipeflow_mcp.orchestration`
- MUST NOT import `pipeflow_mcp.models` (except fsm.states constants)
- MUST NOT import `pipeflow_mcp.storage` / `.dao`
- MUST NOT import `pipeflow_mcp.errors`
- MUST NOT import `pipeflow_mcp.spec`

`transitions.MachineError` propagates from `trigger(action)` unchanged. The
orchestration layer catches it and raises `IllegalTransition` (v3.2 §7).

The FSM is a process-level singleton; thread-safety relies on the
single-writer assumption (CLAUDE.md invariant 3): one host process emits
`advance_stage` calls at a time. Concurrent writers would race on
`_machine.state` and produce inconsistent transition events.

The FSM is unaware of idempotency. Self-idempotent (state, action) pairs
(e.g. `complete` on `succeeded`) are illegal at the FSM layer; the
orchestration layer's `_IDEMPOTENT` check short-circuits them before
`trigger(action)` is called.
"""

from __future__ import annotations

from transitions import Machine

from pipeflow_mcp.fsm import states as _s

# Valid transitions per v3.2 §2.2 + RFC-004 §6.3: 7 real state changes.
# Self-idempotent (state, action) pairs are NOT declared here — the
# `_IDEMPOTENT` map below defines them.
_VALID_TRANSITIONS: list[dict[str, str]] = [
    {"trigger": "start", "source": _s.PENDING, "dest": _s.RUNNING},
    {"trigger": "complete", "source": _s.RUNNING, "dest": _s.SUCCEEDED},
    {"trigger": "fail", "source": _s.RUNNING, "dest": _s.FAILED},
    {"trigger": "skip", "source": _s.PENDING, "dest": _s.SKIPPED},
    {"trigger": "skip", "source": _s.RUNNING, "dest": _s.SKIPPED},   # RFC-004 §6.3
    {"trigger": "retry", "source": _s.FAILED, "dest": _s.RUNNING},
    {"trigger": "skip", "source": _s.FAILED, "dest": _s.SKIPPED},    # RFC-004 §6.3
]

# Idempotent: action that, on this state, is a no-op (return current).
# This is a property of the FSM state×action matrix — it belongs in the
# FSM layer, not in orchestration.
_IDEMPOTENT: dict[str, frozenset[str]] = {
    _s.SUCCEEDED: frozenset({"complete"}),
    _s.FAILED: frozenset({"fail"}),
    _s.SKIPPED: frozenset({"skip"}),
}

# Singleton machine instance.
_machine = Machine(
    states=list(_s.ALL_STATES),
    transitions=_VALID_TRANSITIONS,
    initial=_s.PENDING,
    auto_transitions=False,
    send_event=False,
)


def trigger(action: str) -> str:
    """Apply an action; return the resulting state string.

    Raises `transitions.MachineError` for illegal transitions (the
    orchestration layer translates to `IllegalTransition`, v3.2 §7).

    Note: `transitions.Machine.trigger()` returns `bool` (success flag),
    not the new state. We capture the new state by reading the machine's
    current state after a successful trigger.
    """
    _machine.trigger(action)
    return str(_machine.state)


def state() -> str:
    """Return the current FSM state (for tests/diagnostics)."""
    return str(_machine.state)


def reset() -> None:
    """Reset FSM to initial state. Test-only helper."""
    _machine.set_state(_s.PENDING)


def set_state(state: str) -> None:
    """Force the FSM into the given state (synchronization helper).

    The FSM layer is stage-agnostic; the orchestration layer uses this to
    align the singleton FSM with a stage's DB state before triggering an
    action. This is the only legitimate use of `set_state` outside tests.
    """
    _machine.set_state(state)

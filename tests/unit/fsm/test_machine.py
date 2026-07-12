"""FSM unit tests (v3.2 §2.2 + RFC-004 §6.3): 7 valid + 18 invalid transitions + layer isolation.

The FSM layer is a singleton, so we reset between tests. The FSM is unaware
of idempotency: self-idempotent (state, action) pairs (e.g. `complete` on
`succeeded`) raise `transitions.MachineError`. The orchestration layer's
`_IDEMPOTENT` check short-circuits these calls before they reach the FSM
(see `tests/integration/test_advance_idempotent.py`).
"""

from __future__ import annotations

import inspect

import pytest
import transitions

from pipeflow_mcp.fsm import reset, state, states, trigger

# (action, source_state) pairs that ARE valid (v3.2 §2.2 + RFC-004 §6.3):
# 7 real state changes. Self-idempotent pairs are NOT valid FSM transitions.
VALID_ACTIONS: list[tuple[str, str]] = [
    ("start", states.PENDING),
    ("complete", states.RUNNING),
    ("fail", states.RUNNING),
    ("skip", states.PENDING),
    ("skip", states.RUNNING),    # RFC-004 §6.3
    ("retry", states.FAILED),
    ("skip", states.FAILED),     # RFC-004 §6.3
]


def _to(source: str, action: str) -> str:
    """Force the FSM into `source` state, then call `trigger(action)`.

    Returns the new state string. The FSM is a singleton; tests must
    reset it before each call.
    """
    reset()
    cur = state()
    # Walk to `source` via a known path.
    if source == states.PENDING:
        pass
    elif source == states.RUNNING:
        if cur != states.PENDING:
            reset()
        trigger("start")
    elif source == states.SUCCEEDED:
        if cur != states.PENDING:
            reset()
        trigger("start")
        trigger("complete")
    elif source == states.FAILED:
        if cur != states.PENDING:
            reset()
        trigger("start")
        trigger("fail")
    elif source == states.SKIPPED:
        if cur != states.PENDING:
            reset()
        trigger("skip")
    else:
        raise ValueError(f"unknown source: {source}")
    assert state() == source, f"expected {source}, got {state()}"
    return trigger(action)


# --- 7 valid transitions (one per valid pair) ---


def test_start_pending_to_running() -> None:
    new = _to(states.PENDING, "start")
    assert new == states.RUNNING


def test_complete_running_to_succeeded() -> None:
    new = _to(states.RUNNING, "complete")
    assert new == states.SUCCEEDED


def test_fail_running_to_failed() -> None:
    new = _to(states.RUNNING, "fail")
    assert new == states.FAILED


def test_skip_pending_to_skipped() -> None:
    new = _to(states.PENDING, "skip")
    assert new == states.SKIPPED


def test_skip_running_to_skipped() -> None:
    """RFC-004 §6.3: running→skip is a valid transition."""
    new = _to(states.RUNNING, "skip")
    assert new == states.SKIPPED


def test_retry_failed_to_running() -> None:
    new = _to(states.FAILED, "retry")
    assert new == states.RUNNING


def test_skip_failed_to_skipped() -> None:
    """RFC-004 §6.3: failed→skip is a valid transition."""
    new = _to(states.FAILED, "skip")
    assert new == states.SKIPPED


# --- 18 invalid transitions (5 actions x 5 states = 25 - 7 valid = 18) ---


@pytest.mark.parametrize(
    ("action", "source"),
    [
        # From PENDING: only start, skip valid
        ("complete", states.PENDING),
        ("fail", states.PENDING),
        ("retry", states.PENDING),
        # From RUNNING: only complete, fail, skip valid
        ("start", states.RUNNING),
        ("retry", states.RUNNING),
        # From SUCCEEDED: no valid transitions (complete/succeeded was
        # previously self-idempotent, now illegal at the FSM layer)
        ("start", states.SUCCEEDED),
        ("complete", states.SUCCEEDED),
        ("fail", states.SUCCEEDED),
        ("skip", states.SUCCEEDED),
        ("retry", states.SUCCEEDED),
        # From FAILED: only retry, skip valid; fail/failed was previously
        # self-idempotent, now illegal at the FSM layer
        ("start", states.FAILED),
        ("fail", states.FAILED),
        ("complete", states.FAILED),
        # From SKIPPED: no valid transitions; skip/skipped was previously
        # self-idempotent, now illegal at the FSM layer
        ("start", states.SKIPPED),
        ("skip", states.SKIPPED),
        ("complete", states.SKIPPED),
        ("fail", states.SKIPPED),
        ("retry", states.SKIPPED),
    ],
)
def test_invalid_transition_raises(action: str, source: str) -> None:
    """The remaining 18 (action, state) pairs raise MachineError."""
    with pytest.raises(transitions.MachineError):
        _to(source, action)


# --- 5x5 matrix completeness ---


def test_transition_matrix_count() -> None:
    """Total (action, state) combinations = 25; 7 valid + 18 invalid."""
    assert len(VALID_ACTIONS) == 7
    all_pairs = [
        (a, s) for a in ("start", "complete", "fail", "retry", "skip") for s in states.ALL_STATES
    ]
    invalid = [p for p in all_pairs if p not in VALID_ACTIONS]
    assert len(invalid) == 18


# --- Explicit assertion: FSM rejects self-idempotent pairs (refactor contract)


@pytest.mark.parametrize(
    ("action", "source"),
    [
        ("complete", states.SUCCEEDED),
        ("fail", states.FAILED),
        ("skip", states.SKIPPED),
    ],
)
def test_fsm_rejects_self_idempotent(action: str, source: str) -> None:
    """The 3 self-idempotent (state, action) pairs MUST raise MachineError.

    These pairs were previously declared as self-transitions in the FSM
    (so `trigger` would succeed and return the same state). After the
    `refactor-fsm-idempotency` change, the FSM no longer knows about
    idempotency; orchestration short-circuits these calls BEFORE reaching
    the FSM. The FSM must raise for these pairs as for any other illegal
    transition.
    """
    with pytest.raises(transitions.MachineError):
        _to(source, action)


# --- Layer isolation: FSM MUST NOT import business modules ---


def test_fsm_layer_has_no_business_imports() -> None:
    """v3.2 §2 invariant: `fsm/` is pure (no orchestration/storage/models/etc)."""
    forbidden = (
        "pipeflow_mcp.orchestration",
        "pipeflow_mcp.storage",
        "pipeflow_mcp.models",
        "pipeflow_mcp.errors",
        "pipeflow_mcp.spec",
    )
    for mod_name in (
        "pipeflow_mcp.fsm",
        "pipeflow_mcp.fsm.machine",
        "pipeflow_mcp.fsm.derived",
        "pipeflow_mcp.fsm.states",
    ):
        src = inspect.getsource(__import__(mod_name, fromlist=["*"]))
        for forbidden_mod in forbidden:
            assert f"import {forbidden_mod}" not in src and f"from {forbidden_mod}" not in src, (
                f"{mod_name} must not import {forbidden_mod}"
            )

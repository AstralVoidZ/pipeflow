"""Hook bus — the core's extension point for modules.

v0.4.0 starts with ONE hook (``before_advance``), not five.
v0.9.0 adds ``after_advance`` and ``on_report_submit``.
Additional hooks (``on_get``, ``on_list``, ``on_note``)
will be added only when a specific module requires them.

Developer contract
------------------
Modules register callbacks during ``Module.register(hooks)``, which is
called at server startup. Registration order determines callback firing
order.

- ``before_advance``: fires BEFORE the FSM trigger, WITHIN the
  transaction. Callbacks receive ``conn`` (the transaction's connection).
  Exceptions propagate and roll back the transaction.
- ``after_advance``: fires AFTER the FSM trigger + transaction commit.
  ``conn`` is ``None`` (transaction closed). Callbacks receive
  ``pipeline_id``, ``stage_id``, ``action``, ``stage``, ``new_state``,
  ``result``, ``error``, ``reasoning``. Exceptions are caught and logged
  (never propagate — commit already happened).
- ``on_report_submit``: fires AFTER report insert + transaction commit.
  ``conn`` is ``None``. Callbacks receive ``pipeline_id``, ``stage_id``,
  ``report_type``, ``report``. Exceptions are caught and logged.

Capability query via ``has_capability(name)`` lets the core skip its
own fallback enforcement when a loaded module provides the enforcement
(v0.8.0).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

__all__ = ["HookBus"]

log = logging.getLogger(__name__)

# ── hook callback signatures ──
# Each hook defines a typed callback receiving **ctx fields.
# Modules only access the fields they need (duck-typing via **ctx).

BeforeAdvanceCallback = Callable[..., None]
"""Callback signature for ``before_advance`` hook.

Receives keyword arguments:
    conn: sqlite3.Connection   # the transaction's connection (v0.7.1)
    pipeline_id: str
    stage_id: str
    action: str
    stage: Stage               # dataclass with .result_schema, .state, etc.
    result: dict | None
    reasoning: str | None

May raise any exception to abort the advance. The exception
propagates through the core's transaction → rollback.
"""

AfterAdvanceCallback = Callable[..., None]
"""Callback signature for ``after_advance`` hook (v0.9.0).

Receives keyword arguments:
    pipeline_id: str
    stage_id: str
    action: str
    stage: Stage               # the stage BEFORE the transition
    new_state: str             # the stage state AFTER the transition
    result: dict | None
    error: str | None
    reasoning: str | None

Fires AFTER the transaction commits.  Exceptions are caught and logged
(never propagate).
"""

OnReportSubmitCallback = Callable[..., None]
"""Callback signature for ``on_report_submit`` hook (v0.9.0).

Receives keyword arguments:
    pipeline_id: str
    stage_id: str
    report_type: str
    report: Report             # the inserted Report dataclass

Fires AFTER the transaction commits.  Exceptions are caught and logged
(never propagate).
"""


class HookBus:
    """Lightweight hook registry — not a full pub/sub bus.

    v0.4.0: ``before_advance`` only.
    v0.8.0: +``_capabilities`` set for capability query.
    v0.9.0: +``after_advance``, +``on_report_submit``.
    """

    def __init__(self) -> None:
        self._before_advance: list[BeforeAdvanceCallback] = []
        self._after_advance: list[AfterAdvanceCallback] = []
        self._on_report_submit: list[OnReportSubmitCallback] = []
        self._capabilities: set[str] = set()

    # ── public registration API (called by modules) ──

    def before_advance(self, callback: BeforeAdvanceCallback) -> None:
        """Register a callback that fires before every ``advance_stage``.

        Callbacks are called in registration order. Any callback may
        raise to abort the advance (transaction is rolled back by the
        core orchestration layer).
        """
        self._before_advance.append(callback)
        log.debug("before_advance hook registered: %s", callback)

    def after_advance(self, callback: AfterAdvanceCallback) -> None:
        """Register a callback that fires after every successful advance."""
        self._after_advance.append(callback)
        log.debug("after_advance hook registered: %s", callback)

    def on_report_submit(self, callback: OnReportSubmitCallback) -> None:
        """Register a callback that fires after every report submission."""
        self._on_report_submit.append(callback)
        log.debug("on_report_submit hook registered: %s", callback)

    def register_capability(self, name: str) -> None:
        """Declare that a loaded module provides a named capability.

        The core uses ``has_capability(name)`` to decide whether to
        skip its own fallback enforcement for that capability.
        """
        self._capabilities.add(name)
        log.debug("capability registered: %s", name)

    def has_capability(self, name: str) -> bool:
        """Return True if any loaded module claims the given capability."""
        return name in self._capabilities

    # ── internal firing API (called by orchestration layer) ──

    def _fire_before_advance(self, **ctx: Any) -> None:
        """Fire all registered ``before_advance`` callbacks.

        Called by ``orchestration/advance.py`` BEFORE the FSM trigger
        but WITHIN the transaction.  ``ctx`` MUST include ``conn``
        (the transaction's sqlite3.Connection) so callbacks reuse it
        instead of opening independent connections.

        Any exception propagates up and rolls back the transaction.
        """
        for cb in self._before_advance:
            cb(**ctx)

    def _fire_after_advance(self, **ctx: Any) -> None:
        """Fire all registered ``after_advance`` callbacks.

        Called AFTER the FSM trigger + transaction commit.
        Exceptions are caught and logged — never propagate.
        """
        for cb in self._after_advance:
            try:
                cb(**ctx)
            except Exception:
                log.exception("after_advance callback raised: %s", cb)

    def _fire_on_report_submit(self, **ctx: Any) -> None:
        """Fire all registered ``on_report_submit`` callbacks.

        Called AFTER the report insert + transaction commit.
        Exceptions are caught and logged — never propagate.
        """
        for cb in self._on_report_submit:
            try:
                cb(**ctx)
            except Exception:
                log.exception("on_report_submit callback raised: %s", cb)

"""validate module — result_schema validation extracted from core (v0.8.0).

This module proves the module contract: it registers a ``before_advance``
hook that validates the result shape when an agent calls ``complete`` with
a ``result_schema``-constrained stage.

v0.8.0: module imports its own inlined validation logic from
``modules.validate.result_validator`` — no more imports from
``pipeflow_mcp.spec.*``.

When enabled (``PIPEFLOW_MODULES=validate``): validates result against
the JSON Schema stored in ``stage.result_schema``. Raises
``StageResultInvalid`` to abort the advance.

When disabled (default): no validation. The core's FSM still works
correctly — it just doesn't enforce result shapes.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def _validate_result_callback(
    *,
    pipeline_id: str,
    stage_id: str,
    action: str,
    stage: Any,
    result: dict[str, Any] | None = None,
    **ctx: Any,
) -> None:
    """before_advance hook: validate result against stage.result_schema.

    Only fires for ``action='complete'`` with a non-None result and a
    stage that carries a ``result_schema``.
    """
    if action != "complete":
        return
    if result is None:
        return  # escape hatch — core handles WARNING event
    if stage.result_schema is None:
        return

    from pipeflow_mcp.errors import StageResultInvalid
    from pipeflow_mcp.modules.validate.result_validator import validate_result

    try:
        validate_result(stage_id, stage.result_schema, result)
    except StageResultInvalid as exc:
        logger.warning(
            "stage_result_invalid stage_id=%s size_bytes=%s depth=%s errors=%s",
            stage_id,
            exc.size_bytes,
            exc.depth,
            exc.errors,
        )
        logger.debug(
            "stage_result_invalid_detail stage_id=%s errors=%s",
            stage_id,
            exc.errors,
        )
        raise


class ValidateModule:
    """validate module — one hook, zero tools, zero schema migrations."""

    name = "validate"
    version = "1.0.0"

    def register(self, hooks: object) -> None:
        hooks.before_advance(_validate_result_callback)  # type: ignore[attr-defined]
        hooks.register_capability("result_validation")  # type: ignore[attr-defined]


def create() -> ValidateModule:
    return ValidateModule()

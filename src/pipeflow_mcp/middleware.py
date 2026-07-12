"""Tool-level middleware for cross-cutting concerns.

FastMCP stdio transport has no native middleware hooks (those exist only
for HTTP transports via Starlette). This module provides a lightweight
alternative using an async context manager pattern.

Usage in server.py::

    _stack = MiddlewareStack(RequestIdMiddleware())

    @mcp.tool(...)
    async def _create(..., ctx=None) -> CreateResponse:
        if ctx:
            await ctx.info(...)
        try:
            async with _stack.instrument("pipeflow_create", ctx):
                return lifecycle_tools.create(...)
        except Exception as e:
            if ctx:
                await ctx.error(...)
            raise
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from mcp.server.fastmcp import Context

__all__ = [
    "ToolMiddleware",
    "MiddlewareStack",
    "RequestIdMiddleware",
    "RateLimitMiddleware",
    "RateLimiter",
    "TokenBucketLimiter",
    "get_request_id",
]

# Per-asyncio-task context variable for the current request_id.
# Set by RequestIdMiddleware.before(), cleared by .after().
_request_id_ctx: ContextVar[str] = ContextVar("pipeflow_request_id", default="-")


def get_request_id() -> str:
    """Return the current request_id, or '-' if no middleware is active."""
    return _request_id_ctx.get()


@runtime_checkable
class ToolMiddleware(Protocol):
    """Protocol for tool-level middleware hooks.

    ``before`` runs before the core tool call (context injection).
    ``after`` runs after success or failure (cleanup), guaranteed by
    the stack's ``finally`` block.
    """

    async def before(self, ctx: Context[Any, Any, Any] | None, tool_name: str) -> None: ...
    async def after(
        self, ctx: Context[Any, Any, Any] | None, tool_name: str, error: Exception | None
    ) -> None: ...


class MiddlewareStack:
    """Ordered chain of tool middlewares with onion-style invocation.

    ``before`` hooks run in registration order.
    ``after`` hooks run in REVERSE order (classic onion pattern).
    ``after`` is guaranteed to run even if ``before`` or the tool body
    raises, via ``finally``.
    """

    def __init__(self, *middlewares: ToolMiddleware) -> None:
        self._middlewares = list(middlewares)

    @asynccontextmanager
    async def instrument(
        self, tool_name: str, ctx: Context[Any, Any, Any] | None
    ) -> AsyncIterator[None]:
        """Async context manager that wraps a tool invocation.

        Usage::

            async with _stack.instrument("pipeflow_create", ctx):
                return lifecycle_tools.create(...)
        """
        # before hooks: registration order
        for mw in self._middlewares:
            await mw.before(ctx, tool_name)

        error: Exception | None = None
        try:
            yield
        except Exception as exc:
            error = exc
            raise
        finally:
            # after hooks: reverse order (onion unwrap)
            for mw in reversed(self._middlewares):
                await mw.after(ctx, tool_name, error)


# ── Rate limiting ───────────────────────────────────────────────────────


@runtime_checkable
class RateLimiter(Protocol):
    """Protocol for per-key rate limiting.

    Implementations raise ``RateLimitExceeded`` when the caller should
    be rejected, or return silently on success.

    ``acquire`` is intentionally synchronous — token-bucket accounting
    is pure in-memory arithmetic (no I/O), so async adds overhead with
    no benefit.  This also allows implementations to be used in both
    sync and async contexts.

    ``key`` is a domain-agnostic bucket identifier.  For per-tool rate
    limiting, the caller passes the tool name as the key.
    ``client_id`` is not included — the current single-writer SQLite
    architecture (invariant 1) has no multi-tenant isolation need.
    It can be added as a future extension when multi-tenancy is required.
    """

    def acquire(self, key: str) -> None: ...


class TokenBucketLimiter:
    """Token-bucket rate limiter — per-key bucket.

    Uses stdlib ``time.monotonic()`` only (zero external dependencies).
    Set ``calls_per_minute=0`` to disable rate limiting entirely.
    """

    def __init__(self, calls_per_minute: float) -> None:
        self._rate = calls_per_minute
        self._buckets: dict[str, tuple[float, float]] = {}

    def acquire(self, key: str) -> None:
        if self._rate <= 0:
            return
        now = time.monotonic()
        tokens, last = self._buckets.get(key, (self._rate, now))
        # Refill tokens based on elapsed time.
        elapsed = now - last
        tokens = min(self._rate, tokens + elapsed * self._rate / 60.0)
        if tokens < 1.0:
            from pipeflow_mcp.errors import RateLimitExceeded

            raise RateLimitExceeded(
                f"rate limit {int(self._rate)}/min exceeded for tool {key!r}"
            )
        self._buckets[key] = (tokens - 1.0, now)


class RateLimitMiddleware:
    """Token-bucket rate limiter — per-tool bucket, configurable via env var.

    Delegates to a ``RateLimiter`` implementation (default: ``TokenBucketLimiter``).
    Set ``PIPEFLOW_RATE_LIMIT=0`` to disable rate limiting entirely.
    Default: 60 calls per minute per tool.
    """

    def __init__(
        self,
        calls_per_minute: int = 60,
        limiter: RateLimiter | None = None,
    ) -> None:
        self._limiter: RateLimiter = limiter or TokenBucketLimiter(calls_per_minute)

    async def before(self, ctx: Context[Any, Any, Any] | None, tool_name: str) -> None:
        self._limiter.acquire(tool_name)

    async def after(
        self, ctx: Context[Any, Any, Any] | None, tool_name: str, error: Exception | None
    ) -> None:
        pass  # No refund on error


class RequestIdMiddleware:
    """Injects ``ctx.request_id`` into the module-level ContextVar.

    Every log line emitted during the tool call (across all layers —
    DAO, orchestrator, FSM) can read this value via ``get_request_id()``.
    Clears the value after the tool call completes.

    ``ctx.request_id`` is a guaranteed property on ``fastmcp.Context``
    (verified against ``mcp>=1.27``).  No defensive ``getattr`` needed.
    """

    async def before(self, ctx: Context[Any, Any, Any] | None, tool_name: str) -> None:
        _request_id_ctx.set(ctx.request_id if ctx is not None else "-")

    async def after(
        self, ctx: Context[Any, Any, Any] | None, tool_name: str, error: Exception | None
    ) -> None:
        _request_id_ctx.set("-")

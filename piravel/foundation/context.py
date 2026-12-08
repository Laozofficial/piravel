"""The per-request context.

One `Context` is created for every request and torn down after it. Controllers
can receive the whole thing (`c: ctx.Context`) or a slice of it (`request:
ctx.Request`). Code that is not a controller reaches the current one with
`context()`, backed by contextvars so it is safe under threads and async.

Outside a request, in a queue job or console command, `context()` still returns
a Context, with `request` set to None. That is a documented fact, not an error.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_current: ContextVar["Context | None"] = ContextVar("piravel_context", default=None)


class Context:
    """Everything that belongs to the current request, behind one object."""

    def __init__(this, request: Any = None) -> None:
        this.request = request
        this._shared: dict[str, Any] = {}

    def set(this, key: str, value: Any) -> "Context":
        """Hand a value forward, typically from middleware to a controller."""
        this._shared[key] = value
        return this

    def get(this, key: str, default: Any = None) -> Any:
        return this._shared.get(key, default)

    def has(this, key: str) -> bool:
        return key in this._shared

    def __enter__(this) -> "Context":
        this._resetToken = _current.set(this)
        return this

    def __exit__(this, *_exceptionInfo: object) -> None:
        _current.reset(this._resetToken)


def context() -> Context:
    """The current request's Context, or an empty one outside a request."""
    current = _current.get()
    if current is None:
        current = Context()
        _current.set(current)
    return current

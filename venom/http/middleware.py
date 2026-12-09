"""Middleware, Laravel's way.

    class EnsureTokenIsValid(Middleware):
        def handle(this, request: ctx.Request, next):
            if request.input('token') != 'my-secret-token':
                return redirect('/home')
            return next(request)

Middleware is registered in bootstrap/app.py (Laravel 11's shape) or a service provider:

    app.middleware.alias('subscribed', EnsureUserIsSubscribed)
    app.middleware.append(LogRequests)                 # global
    app.middleware.appendToGroup('web', TrackVisits)

Routes name middleware by alias: `Route.get(...).middleware('auth', 'can:update,post')`. A
middleware's `handle` may take the request only, or the request and its parameters; the
part after the colon is split on commas and passed as extra positional strings.
"""

from __future__ import annotations

import inspect
from typing import Any, Callable


class Middleware:
    """Extend this and write handle(this, request, next)."""

    def handle(this, request: Any, next: Callable[[Any], Any], *parameters: str) -> Any:
        return next(request)


class MiddlewareRegistry:
    def __init__(this) -> None:
        this.globalMiddleware: list[Any] = []
        this.groups: dict[str, list[Any]] = {"web": [], "api": []}
        this.aliases: dict[str, Any] = {}
        this.priority: list[Any] = []

    # Global ---------------------------------------------------------------------------------------

    def append(this, *middleware: Any) -> "MiddlewareRegistry":
        this.globalMiddleware.extend(middleware)
        return this

    def prepend(this, *middleware: Any) -> "MiddlewareRegistry":
        this.globalMiddleware[:0] = list(middleware)
        return this

    def remove(this, *middleware: Any) -> "MiddlewareRegistry":
        this.globalMiddleware = [item for item in this.globalMiddleware if item not in middleware]
        for group in this.groups.values():
            group[:] = [item for item in group if item not in middleware]
        return this

    use = append

    # Groups ----------------------------------------------------------------------------------------

    def group(this, name: str, middleware: list[Any]) -> "MiddlewareRegistry":
        this.groups[name] = list(middleware)
        return this

    def appendToGroup(this, name: str, *middleware: Any) -> "MiddlewareRegistry":
        this.groups.setdefault(name, []).extend(middleware)
        return this

    def prependToGroup(this, name: str, *middleware: Any) -> "MiddlewareRegistry":
        this.groups.setdefault(name, [])[:0] = list(middleware)
        return this

    def removeFromGroup(this, name: str, *middleware: Any) -> "MiddlewareRegistry":
        this.groups[name] = [item for item in this.groups.get(name, []) if item not in middleware]
        return this

    def web(this, append: list[Any] | None = None, prepend: list[Any] | None = None, remove: list[Any] | None = None) -> "MiddlewareRegistry":
        return this._adjust("web", append, prepend, remove)

    def api(this, append: list[Any] | None = None, prepend: list[Any] | None = None, remove: list[Any] | None = None) -> "MiddlewareRegistry":
        return this._adjust("api", append, prepend, remove)

    def _adjust(this, name: str, append, prepend, remove) -> "MiddlewareRegistry":
        if prepend:
            this.prependToGroup(name, *prepend)
        if append:
            this.appendToGroup(name, *append)
        if remove:
            this.removeFromGroup(name, *remove)
        return this

    # Aliases ----------------------------------------------------------------------------------------

    def alias(this, name: str | dict[str, Any], middleware: Any = None) -> "MiddlewareRegistry":
        if isinstance(name, dict):
            this.aliases.update(name)
        else:
            this.aliases[name] = middleware
        return this

    # Resolving ---------------------------------------------------------------------------------------

    def resolve(this, names: list[Any]) -> list[tuple[Any, list[str]]]:
        """Turn route middleware names into (class, parameters), expanding groups and aliases.
        Each middleware runs once even when it is named twice."""
        resolved: list[tuple[Any, list[str]]] = []
        seen: set[Any] = set()

        def add(item: Any, parameters: list[str]) -> None:
            key = (item, tuple(parameters))
            if key in seen:
                return
            seen.add(key)
            resolved.append((item, parameters))

        def expand(item: Any) -> None:
            if isinstance(item, str):
                name, _colon, rawParameters = item.partition(":")
                parameters = [part for part in rawParameters.split(",")] if rawParameters else []
                if name in this.groups:
                    for member in this.groups[name]:
                        expand(member)
                    return
                if name in this.aliases:
                    add(this.aliases[name], parameters)
                    return
                raise LookupError(
                    f"Middleware [{name}] is not registered. Add `app.middleware.alias('{name}', YourMiddleware)` "
                    f"in bootstrap/app.py or a service provider.")
            add(item, [])

        for item in names:
            expand(item)
        return resolved


class Pipeline:
    """Send a request through middleware and into a destination."""

    def __init__(this, middleware: list[tuple[Any, list[str]]], destination: Callable[[Any], Any]) -> None:
        this.middleware = middleware
        this.destination = destination

    def run(this, request: Any) -> Any:
        return this._step(0)(request)

    def _step(this, index: int) -> Callable[[Any], Any]:
        if index >= len(this.middleware):
            return this.destination
        middlewareClass, parameters = this.middleware[index]
        nextStep = this._step(index + 1)

        def runMiddleware(request: Any) -> Any:
            instance = middlewareClass() if isinstance(middlewareClass, type) else middlewareClass
            handler = getattr(instance, "handle", instance)
            if parameters and _acceptsParameters(handler):
                return handler(request, nextStep, *parameters)
            return handler(request, nextStep)

        return runMiddleware


def _acceptsParameters(handler: Callable) -> bool:
    try:
        parameters = list(inspect.signature(handler).parameters.values())
    except (TypeError, ValueError):
        return True
    named = [parameter for parameter in parameters if parameter.name != "this"]
    return len(named) > 2 or any(parameter.kind is inspect.Parameter.VAR_POSITIONAL for parameter in named)

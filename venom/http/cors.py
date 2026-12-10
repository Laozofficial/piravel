"""Cross-Origin Resource Sharing, configured in config/cors.py exactly as Laravel's is:

    config = {
        'paths': ['api/*', 'sanctum/csrf-cookie'],
        'allowed_methods': ['*'],
        'allowed_origins': ['*'],
        'allowed_origins_patterns': [],
        'allowed_headers': ['*'],
        'exposed_headers': [],
        'max_age': 0,
        'supports_credentials': False,
    }

HandleCors runs in front of the router for every request, so a preflight OPTIONS request is
answered even when the route only accepts GET or POST.
"""

from __future__ import annotations

import fnmatch
import re
from typing import Any, Awaitable, Callable

CORS_DEFAULTS: dict[str, Any] = {
    "paths": ["api/*", "sanctum/csrf-cookie"],
    "allowed_methods": ["*"],
    "allowed_origins": ["*"],
    "allowed_origins_patterns": [],
    "allowed_headers": ["*"],
    "exposed_headers": [],
    "max_age": 0,
    "supports_credentials": False,
}

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]


def corsSettings(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    from venom.support.config import config

    settings = dict(CORS_DEFAULTS)
    configured = config("cors")
    if isinstance(configured, dict):
        settings.update(configured)
    settings.update(overrides or {})
    return settings


class HandleCors:
    """ASGI middleware. Reads config('cors') once, when the application is built."""

    def __init__(this, app: Callable[[Scope, Receive, Send], Awaitable[None]], settings: dict[str, Any] | None = None) -> None:
        this.app = app
        this.settings = corsSettings(settings)
        this.paths = [str(path) for path in this.settings.get("paths") or []]
        this.allowedOrigins = [str(origin) for origin in this.settings.get("allowed_origins") or []]
        this.originPatterns = [re.compile(str(pattern)) for pattern in this.settings.get("allowed_origins_patterns") or []]
        this.allowedMethods = [str(method).upper() for method in this.settings.get("allowed_methods") or []]
        this.allowedHeaders = [str(header).lower() for header in this.settings.get("allowed_headers") or []]
        this.exposedHeaders = [str(header) for header in this.settings.get("exposed_headers") or []]
        this.maxAge = this.settings.get("max_age")
        this.supportsCredentials = bool(this.settings.get("supports_credentials"))

    async def __call__(this, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not this.hasMatchingPath(scope.get("path", "/")):
            await this.app(scope, receive, send)
            return
        headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope.get("headers", [])}
        origin = headers.get("origin")
        if scope["method"] == "OPTIONS" and origin and "access-control-request-method" in headers:
            await this._preflight(origin, headers, scope, receive, send)
            return

        async def sendWithCors(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start" and origin:
                responseHeaders = list(message.get("headers", []))
                for name, value in this.actualHeaders(origin).items():
                    responseHeaders.append((name.lower().encode("latin-1"), value.encode("latin-1")))
                message = {**message, "headers": responseHeaders}
            await send(message)

        await this.app(scope, receive, sendWithCors)

    def hasMatchingPath(this, path: str) -> bool:
        trimmed = path.strip("/") or "/"
        for pattern in this.paths:
            pattern = pattern.strip("/") or "/"
            if trimmed == pattern or fnmatch.fnmatchcase(trimmed, pattern):
                return True
        return False

    def isOriginAllowed(this, origin: str) -> bool:
        if "*" in this.allowedOrigins or origin in this.allowedOrigins:
            return True
        return any(pattern.fullmatch(origin) for pattern in this.originPatterns)

    def _originHeaders(this, origin: str) -> dict[str, str]:
        headers: dict[str, str] = {}
        allowAll = "*" in this.allowedOrigins
        if allowAll and not this.supportsCredentials:
            headers["Access-Control-Allow-Origin"] = "*"
        elif this.isOriginAllowed(origin):
            headers["Access-Control-Allow-Origin"] = origin
            headers["Vary"] = "Origin"
        if this.supportsCredentials:
            headers["Access-Control-Allow-Credentials"] = "true"
        return headers

    def actualHeaders(this, origin: str) -> dict[str, str]:
        headers = this._originHeaders(origin)
        if this.exposedHeaders:
            headers["Access-Control-Expose-Headers"] = ", ".join(this.exposedHeaders)
        return headers

    def preflightHeaders(this, origin: str, requestHeaders: dict[str, str]) -> dict[str, str]:
        headers = this._originHeaders(origin)
        requestedMethod = requestHeaders.get("access-control-request-method", "").upper()
        if "*" in this.allowedMethods:
            headers["Access-Control-Allow-Methods"] = requestedMethod
        else:
            headers["Access-Control-Allow-Methods"] = ", ".join(this.allowedMethods)
        requestedHeaders = requestHeaders.get("access-control-request-headers", "")
        if "*" in this.allowedHeaders:
            if requestedHeaders:
                headers["Access-Control-Allow-Headers"] = requestedHeaders
        elif this.allowedHeaders:
            headers["Access-Control-Allow-Headers"] = ", ".join(this.allowedHeaders)
        if this.maxAge is not None:
            headers["Access-Control-Max-Age"] = str(int(this.maxAge))
        vary = [part for part in (headers.get("Vary"), "Access-Control-Request-Method") if part]
        headers["Vary"] = ", ".join(vary)
        return headers

    async def _preflight(this, origin: str, requestHeaders: dict[str, str], scope: Scope, receive: Receive, send: Send) -> None:
        from starlette.responses import Response

        response = Response(status_code=204, headers=this.preflightHeaders(origin, requestHeaders))
        await response(scope, receive, send)

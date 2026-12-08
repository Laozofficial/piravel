"""Responses and the `response()` / `redirect()` helpers."""

from __future__ import annotations

from typing import Any

from starlette.responses import HTMLResponse, JSONResponse
from starlette.responses import RedirectResponse as _Redirect
from starlette.responses import Response


class ResponseFactory:
    def make(this, content: str = "", status: int = 200, headers: dict | None = None) -> Response:
        return HTMLResponse(content, status_code=status, headers=headers)

    def json(this, data: Any = None, status: int = 200, headers: dict | None = None) -> Response:
        return JSONResponse(data, status_code=status, headers=headers)

    def noContent(this, status: int = 204) -> Response:
        return Response(status_code=status)

    def redirectTo(this, url: str, status: int = 302) -> Response:
        return _Redirect(url, status_code=status)

    def view(this, name: str, data: dict | None = None, status: int = 200) -> Response:
        from piravel.view import view

        return HTMLResponse(view(name, data or {}), status_code=status)


class Redirector:
    def __init__(this, url: str | None = None, status: int = 302) -> None:
        this._url = url
        this._status = status

    def to(this, url: str, status: int = 302) -> "Redirector":
        this._url, this._status = url, status
        return this

    def route(this, name: str, params: dict | Any = None, status: int = 302) -> "Redirector":
        from piravel.routing import Route

        if params is not None and not isinstance(params, dict):
            key = getattr(params, "getRouteKey", lambda: getattr(params, "id", params))()
            route = Route.router.byName(name)
            first = _firstParam(route.uri) if route else None
            params = {first: key} if first else {}
        this._url = Route.router.url(name, params)
        this._status = status
        return this

    def back(this, fallback: str = "/") -> "Redirector":
        this._url = fallback
        return this

    def with_(this, key: str, value: Any) -> "Redirector":
        """Flash data placeholder until sessions land."""
        return this

    def toResponse(this) -> Response:
        return _Redirect(this._url or "/", status_code=this._status)


def response(content: Any = None, status: int = 200, headers: dict | None = None) -> Any:
    if content is None and status == 200 and headers is None:
        return ResponseFactory()
    if isinstance(content, (dict, list)):
        return JSONResponse(content, status_code=status, headers=headers)
    return HTMLResponse("" if content is None else str(content), status_code=status, headers=headers)


def redirect(url: str | None = None, status: int = 302) -> Redirector:
    return Redirector(url, status)


def _firstParam(uri: str) -> str | None:
    import re

    match = re.search(r"\{(\w+)\}", uri)
    return match.group(1) if match else None

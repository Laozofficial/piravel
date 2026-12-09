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
        from venom.http.resources import VenomJsonResponse

        return VenomJsonResponse(data, status_code=status, headers=headers)

    def noContent(this, status: int = 204) -> Response:
        return Response(status_code=status)

    def redirectTo(this, url: str, status: int = 302) -> Response:
        return _Redirect(url, status_code=status)

    def view(this, name: str, data: dict | None = None, status: int = 200) -> Response:
        from venom.view import view

        return HTMLResponse(str(view(name, data or {})), status_code=status)


class Redirector:
    def __init__(this, url: str | None = None, status: int = 302) -> None:
        this._url = url
        this._status = status

    def to(this, url: str, status: int = 302) -> "Redirector":
        this._url, this._status = url, status
        return this

    def route(this, name: str, params: dict | Any = None, status: int = 302) -> "Redirector":
        from venom.routing import Route

        if params is not None and not isinstance(params, dict):
            key = getattr(params, "getRouteKey", lambda: getattr(params, "id", params))()
            route = Route.router.byName(name)
            first = _firstParam(route.uri) if route else None
            params = {first: key} if first else {}
        this._url = Route.router.url(name, params)
        this._status = status
        return this

    def back(this, fallback: str = "/", status: int = 302) -> "Redirector":
        """Where the visitor came from: the session's previous URL, then the Referer, then fallback."""
        from venom.foundation.context import context

        current = context()
        session = current.get("session")
        previous = session.previousUrl() if session is not None else None
        referer = current.request.header("referer") if current.request is not None else None
        this._url = previous or referer or fallback
        this._status = status
        return this

    def intended(this, default: str = "/", status: int = 302) -> "Redirector":
        """Where the visitor wanted to go before the login page interrupted them."""
        session = _session()
        this._url = (session.pull("url.intended") if session is not None else None) or default
        this._status = status
        return this

    def home(this, status: int = 302) -> "Redirector":
        return this.to("/home", status)

    def with_(this, key: str | dict, value: Any = None) -> "Redirector":
        """Flash data for the next request: redirect('/').with_('status', 'Saved!')."""
        session = _session()
        if session is not None:
            items = key if isinstance(key, dict) else {key: value}
            for name, item in items.items():
                session.flash(name, item)
        return this

    def withInput(this, values: dict | None = None) -> "Redirector":
        from venom.foundation.context import context

        session = _session()
        request = context().request
        if session is not None and (values is not None or request is not None):
            session.flashInput(values if values is not None else request.all())
        return this

    def withErrors(this, errors: Any, bag: str = "default") -> "Redirector":
        session = _session()
        if session is not None:
            current = dict(session.get("errors") or {})
            current.update(_errorsToDict(errors))
            session.flash("errors", current)
        return this

    def withCookie(this, name: str, value: str, minutes: int | None = None) -> "Redirector":
        from venom.foundation.context import context

        jar = context().get("cookies")
        if jar is not None:
            jar.queue(name, value, minutes)
        return this

    def getTargetUrl(this) -> str:
        return this._url or "/"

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


def _session() -> Any:
    from venom.foundation.context import context

    return context().get("session")


def _errorsToDict(errors: Any) -> dict[str, list[str]]:
    if hasattr(errors, "getMessageBag"):
        errors = errors.getMessageBag()  # a Validator
    elif hasattr(errors, "errors") and callable(errors.errors) and not hasattr(errors, "toDict"):
        errors = errors.errors()  # a ValidationException
    if hasattr(errors, "toDict"):
        errors = errors.toDict()
    if isinstance(errors, str):
        return {"message": [errors]}
    if isinstance(errors, dict):
        return {key: (value if isinstance(value, list) else [str(value)]) for key, value in errors.items()}
    return {"message": [str(item) for item in errors]}


def back(fallback: str = "/", status: int = 302) -> Redirector:
    return Redirector().back(fallback, status)


def _firstParam(uri: str) -> str | None:
    from venom.routing.route import parameterNames

    names = parameterNames(uri)
    return names[0] if names else None

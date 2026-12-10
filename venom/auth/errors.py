"""Turn the exceptions auth and HTTP raise into responses, the way Laravel's Handler does."""

from __future__ import annotations

import html
from typing import Any

from venom_auth import AuthenticationException, AuthorizationException, OAuthError, TokenException
from venom_validator import ValidationException
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from venom.foundation.context import context
from venom.http.exceptions import STATUS_TEXTS, HttpException


def renderException(request: Any, error: Exception) -> Response | None:
    """A response for the known exceptions, None for anything else."""
    from venom.support.helpers import DumpAndDie

    if isinstance(error, DumpAndDie):
        return error.render(request)
    if isinstance(error, AuthenticationException):
        if request.expectsJson() or not error.redirectTo:
            return JSONResponse({"message": str(error) or "Unauthenticated."}, status_code=401)
        session = context().get("session")
        if session is not None and request.isMethod("GET") and not request.ajax():
            session.put("url.intended", request.fullUrl())
        return RedirectResponse(error.redirectTo, status_code=302)
    if isinstance(error, AuthorizationException):
        status = error.status or 403
        return errorResponse(request, status, str(error) or STATUS_TEXTS.get(status, "Forbidden"))
    if isinstance(error, OAuthError):
        return JSONResponse(error.toDict(), status_code=error.status)
    if isinstance(error, TokenException):
        return errorResponse(request, 401, str(error))
    if isinstance(error, ValidationException):
        return validationResponse(request, error)
    if isinstance(error, HttpException):
        response = errorResponse(request, error.status, error.message)
        for name, value in error.headers.items():
            response.headers[name] = value
        return response
    return None


def errorResponse(request: Any, status: int, message: str) -> Response:
    if request.expectsJson():
        return JSONResponse({"message": message}, status_code=status)
    title = STATUS_TEXTS.get(status, "Error")
    detail = html.escape(message) if message and message != title else ""
    body = (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{status} {title}</title>"
            f"<style>body{{font-family:system-ui,sans-serif;display:flex;min-height:100vh;align-items:center;justify-content:center;"
            f"color:#333;margin:0}}main{{text-align:center}}h1{{font-weight:500;font-size:1.5rem}}span{{color:#999;margin-right:1rem;"
            f"padding-right:1rem;border-right:1px solid #ddd}}p{{color:#666}}</style></head>"
            f"<body><main><h1><span>{status}</span>{title}</h1>{f'<p>{detail}</p>' if detail else ''}</main></body></html>")
    return HTMLResponse(body, status_code=status)



def validationResponse(request: Any, error: ValidationException) -> Response:
    """Laravel's answer to invalid input: 422 JSON for API clients, otherwise back to the form with
    the errors and the old input flashed to the session."""
    if error.response is not None:
        return error.response
    if request.expectsJson():
        return JSONResponse({"message": error.summary(), "errors": error.errors()}, status_code=error.status)
    session = context().get("session")
    if session is not None:
        errors = dict(session.get("errors") or {}) if error.errorBag == "default" else {}
        errors.update(error.errors())
        session.flash("errors", errors)
        if error.errorBag != "default":
            bags = dict(session.get("errorBags") or {})
            bags[error.errorBag] = error.errors()
            session.flash("errorBags", bags)
        session.flashInput(_flashableInput(request))
    target = error.redirectTo or _backUrl(request, session)
    return RedirectResponse(target, status_code=302)


def _flashableInput(request: Any) -> dict:
    from venom_validator.files import isUploadedFile

    from venom.foundation.exceptions import currentExceptions

    hidden = {"password", "password_confirmation", "current_password", "_token", "_method"}
    handler = currentExceptions()
    if handler is not None:
        hidden.update(handler.dontFlashKeys)
    return {key: value for key, value in request.all().items()
            if key not in hidden and not isUploadedFile(value) and not isinstance(value, (bytes, bytearray))}


def _backUrl(request: Any, session: Any) -> str:
    previous = session.previousUrl() if session is not None else None
    return previous or request.header("referer") or "/"

"""Turn the exceptions auth and HTTP raise into responses, the way Laravel's Handler does."""

from __future__ import annotations

import html
from typing import Any

from piravel_auth import AuthenticationException, AuthorizationException, OAuthError, TokenException
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from piravel.foundation.context import context
from piravel.http.exceptions import STATUS_TEXTS, HttpException


def renderException(request: Any, error: Exception) -> Response | None:
    """A response for the known exceptions, None for anything else."""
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

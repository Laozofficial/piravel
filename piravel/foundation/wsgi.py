"""Serving a Piravel app from WSGI servers, for Apache and shared hosting.

Piravel is an ASGI app at heart (`piravel serve`, uvicorn). Most shared hosts only
offer Apache, so the same app is also handed out as WSGI:

    passenger_wsgi.py   cPanel "Setup Python App", Plesk and any Apache with Passenger
    public/index.py     `application` for Apache mod_wsgi (WSGIScriptAlias)
    public/index.cgi    plain Apache with CGI and mod_rewrite, the shared-hosting floor

The two first ones receive a correct WSGI environ from the server. CGI behind a
rewrite rule does not, so runCgi() rebuilds PATH_INFO and SCRIPT_NAME from the
request before the app sees it.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Iterable
from urllib.parse import unquote, urlsplit


class WsgiAdapter:
    """A WSGI callable around the app's ASGI side (a2wsgi runs the event loop for us)."""

    def __init__(this, asgiApp: Any) -> None:
        from a2wsgi import ASGIMiddleware

        this.asgiApp = asgiApp
        this._bridge = ASGIMiddleware(asgiApp)

    def __call__(this, environ: dict, startResponse: Callable) -> Iterable[bytes]:
        return this._bridge(environ, startResponse)


def basePathFor(scriptName: str) -> str:
    """The URL folder the app lives in, from the CGI script's own URL.

    /index.cgi -> ""            (the domain points at public/)
    /public/index.cgi -> ""     (a root .htaccess forwards everything into public/)
    /blog/public/index.cgi -> "/blog"
    """
    folder = scriptName.rsplit("/", 1)[0] if "/" in scriptName else ""
    if folder.endswith("/public"):
        folder = folder[: -len("/public")]
    return folder.rstrip("/")


def cgiEnvironment(environ: dict) -> dict:
    """Fix the paths Apache gives a rewritten CGI request so the router sees /posts, not /index.cgi."""
    fixed = dict(environ)
    requestUri = fixed.get("REQUEST_URI")
    if not requestUri:
        return fixed
    path = unquote(urlsplit(requestUri).path) or "/"
    base = basePathFor(fixed.get("SCRIPT_NAME", ""))
    if base and (path == base or path.startswith(base + "/")):
        path = path[len(base):] or "/"
    fixed["SCRIPT_NAME"] = base
    fixed["PATH_INFO"] = path
    return fixed


def runCgi(application: Callable) -> None:
    """Answer one request as a CGI script, the way public/index.cgi does."""
    from wsgiref.handlers import CGIHandler

    fixed = cgiEnvironment(dict(os.environ))
    os.environ.clear()
    os.environ.update(fixed)
    CGIHandler().run(application)

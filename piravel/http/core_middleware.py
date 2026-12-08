"""The middleware the framework ships in the `web` group: sessions and CSRF."""

from __future__ import annotations

import fnmatch
from typing import Any, Callable

from piravel.foundation.context import context
from piravel.http.exceptions import TokenMismatchException
from piravel.http.middleware import Middleware


class StartSession(Middleware):
    """Load the session named by the cookie before the route, save it and set the cookie after."""

    def handle(this, request: Any, next: Callable[[Any], Any]) -> Any:
        from piravel.foundation.application import Application

        app = Application.current()
        sessions = app.sessions
        session = sessions.fromRequest(request)
        requestContext = context()
        requestContext.set("session", session)
        auth = requestContext.get("auth")
        if auth is not None:
            auth.session = session
        if sessions.shouldCollectGarbage():
            session.store.gc(sessions.lifetime)
        try:
            response = next(request)
        finally:
            # Validation and authorization failures leave the pipeline as exceptions, and the
            # errors they flashed must still reach the next request, so the session is saved
            # and its cookie queued whether or not the action returned.
            if request.isMethod("GET") and not request.ajax() and not request.wantsJson():
                session.setPreviousUrl(request.fullUrl())
            session.save()
            cookies = requestContext.get("cookies")
            if cookies is not None:
                cookies.queue(sessions.cookieName, sessions.cookieValue(session),
                              None if sessions.expireOnClose else sessions.lifetime,
                              path=sessions.path, domain=sessions.domain, secure=sessions.secure,
                              httpOnly=sessions.httpOnly, sameSite=sessions.sameSite)
        return response


class VerifyCsrfToken(Middleware):
    """Every state-changing form post must carry the session's token: `@csrf` in the form, or the
    X-CSRF-TOKEN / X-XSRF-TOKEN header for JavaScript. URIs in `exclude` are skipped."""

    exclude: list[str] = []
    addHttpCookie = True

    def handle(this, request: Any, next: Callable[[Any], Any]) -> Any:
        if this.isReading(request) or this.runningUnitTests() or this.inExceptArray(request) or this.tokensMatch(request):
            response = next(request)
            if this.addHttpCookie:
                this.addCookieToResponse(request)
            return response
        raise TokenMismatchException()

    def runningUnitTests(this) -> bool:
        """Laravel skips CSRF checks under phpunit; Piravel skips them when APP_ENV is testing."""
        from piravel.support.config import config

        return str(config("app.env")) == "testing"

    def isReading(this, request: Any) -> bool:
        return request.method in ("HEAD", "GET", "OPTIONS")

    def inExceptArray(this, request: Any) -> bool:
        path = request.path.strip("/")
        return any(fnmatch.fnmatch(path, pattern.strip("/")) for pattern in this.exclude)

    def tokensMatch(this, request: Any) -> bool:
        import hmac

        session = context().get("session")
        if session is None:
            return True
        token = this.getTokenFromRequest(request)
        return bool(token) and hmac.compare_digest(str(session.token()), str(token))

    def getTokenFromRequest(this, request: Any) -> str | None:
        token = request.input("_token") or request.header("x-csrf-token")
        if not token:
            token = request.header("x-xsrf-token")
        return token

    def addCookieToResponse(this, request: Any) -> None:
        session = context().get("session")
        cookies = context().get("cookies")
        if session is None or cookies is None:
            return
        from piravel.foundation.application import Application

        sessions = Application.current().sessions
        cookies.queue("XSRF-TOKEN", session.token(), sessions.lifetime, path=sessions.path, domain=sessions.domain,
                      secure=sessions.secure, httpOnly=False, sameSite=sessions.sameSite)

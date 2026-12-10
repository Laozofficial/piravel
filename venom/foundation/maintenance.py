"""Maintenance mode: `venom down` puts the application behind a 503 page, `venom up` lifts it.

The flag is the file storage/framework/down, a small JSON document with the options `venom down`
was given. While it exists, PreventRequestsDuringMaintenance answers every request with the
503 page (or the prerendered view, or a redirect), except:

* paths in its `exclude` list,
* visitors holding the bypass cookie, which they get by visiting /{secret} once.

    app.middleware.preventRequestsDuringMaintenance(exclude=['webhooks/*'])
"""

from __future__ import annotations

import base64
import fnmatch
import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

BYPASS_COOKIE = "venom_maintenance"

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]


class MaintenanceMode:
    """The down file of one application."""

    def __init__(this, storagePath: Path) -> None:
        this.file = Path(storagePath) / "framework" / "down"

    def active(this) -> bool:
        return this.file.is_file()

    def data(this) -> dict[str, Any]:
        try:
            payload = json.loads(this.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def activate(this, payload: dict[str, Any]) -> None:
        this.file.parent.mkdir(parents=True, exist_ok=True)
        this.file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def deactivate(this) -> bool:
        if this.file.is_file():
            this.file.unlink()
            return True
        return False


def bypassCookieValue(secret: str, minutes: int = 720) -> str:
    """Laravel's MaintenanceModeBypassCookie: an expiry and its HMAC under the secret."""
    expiresAt = int(time.time()) + minutes * 60
    mac = hmac.new(secret.encode("utf-8"), str(expiresAt).encode("utf-8"), hashlib.sha256).hexdigest()
    payload = json.dumps({"expires_at": expiresAt, "mac": mac})
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def bypassCookieIsValid(cookie: str | None, secret: str) -> bool:
    if not cookie:
        return False
    try:
        payload = json.loads(base64.urlsafe_b64decode(cookie.encode("ascii")).decode("utf-8"))
        expiresAt = int(payload["expires_at"])
        mac = str(payload["mac"])
    except Exception:  # noqa: BLE001  (a tampered cookie is simply not a bypass)
        return False
    expected = hmac.new(secret.encode("utf-8"), str(expiresAt).encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, mac) and expiresAt >= time.time()


class PreventRequestsDuringMaintenance:
    """ASGI middleware in front of the router, so even URLs with no route (like /{secret}) are covered.
    Subclass it and set `exclude`, or call app.middleware.preventRequestsDuringMaintenance(exclude=[...])."""

    exclude: list[str] = []

    def __init__(this, app: Callable[[Scope, Receive, Send], Awaitable[None]], application: Any = None,
                 exclude: list[str] | None = None) -> None:
        this.app = app
        this.application = application
        this.exceptPaths = list(exclude if exclude is not None else this.exclude)

    async def __call__(this, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await this.app(scope, receive, send)
            return
        mode = this._mode()
        if mode is None or not mode.active():
            await this.app(scope, receive, send)
            return
        response = this.respond(scope, mode.data())
        if response is None:
            await this.app(scope, receive, send)
            return
        await response(scope, receive, send)

    def _mode(this) -> MaintenanceMode | None:
        application = this.application
        if application is None:
            from venom.foundation.application import Application

            try:
                application = Application.current()
            except RuntimeError:
                return None
        return MaintenanceMode(application.storagePath())

    def inExceptArray(this, path: str) -> bool:
        trimmed = path.strip("/")
        return any(fnmatch.fnmatch(trimmed, pattern.strip("/")) or trimmed == pattern.strip("/")
                   for pattern in this.exceptPaths)

    def respond(this, scope: Scope, data: dict[str, Any]) -> Any:
        """None lets the request through; anything else is the response to send."""
        from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

        from venom.http.cookies import parseCookieHeader

        path = scope.get("path", "/")
        headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope.get("headers", [])}
        secret = data.get("secret")
        if secret and path.strip("/") == str(secret):
            response = RedirectResponse("/", status_code=302)
            response.set_cookie(BYPASS_COOKIE, bypassCookieValue(str(secret)), max_age=720 * 60, httponly=True,
                                samesite="lax")
            return response
        if secret and bypassCookieIsValid(parseCookieHeader(headers.get("cookie")).get(BYPASS_COOKIE), str(secret)):
            return None
        if this.inExceptArray(path):
            return None
        redirectTo = data.get("redirect")
        if redirectTo and path != redirectTo:
            return RedirectResponse(redirectTo, status_code=302)
        status = int(data.get("status") or 503)
        extraHeaders = {}
        if data.get("retry"):
            extraHeaders["Retry-After"] = str(data["retry"])
        if data.get("refresh"):
            extraHeaders["Refresh"] = str(data["refresh"])
        if data.get("template"):
            return HTMLResponse(str(data["template"]), status_code=status, headers=extraHeaders)
        wantsJson = "application/json" in headers.get("accept", "") or path == "/api" or path.startswith("/api/")
        if wantsJson:
            return JSONResponse({"message": "Service Unavailable"}, status_code=status, headers=extraHeaders)
        from venom.auth.errors import errorResponse

        class _PlainRequest:
            @staticmethod
            def expectsJson() -> bool:
                return False

        response = errorResponse(_PlainRequest(), status, "Service Unavailable")
        response.headers.update(extraHeaders)
        return response

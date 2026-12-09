"""Cookies: reading the request's, queueing the response's.

    cookies: ctx.Cookies

    cookies.get('theme')
    cookies.queue('theme', 'dark', minutes=60 * 24 * 30)
    cookies.forget('theme')

Queued cookies are written onto whatever response the action returns. Values the framework
itself relies on (the session id) are signed with APP_KEY so they cannot be forged.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from http.cookies import SimpleCookie
from typing import Any


class Cookie:
    def __init__(this, name: str, value: str, minutes: int | None = None, path: str = "/", domain: str | None = None,
                 secure: bool = False, httpOnly: bool = True, sameSite: str | None = "lax") -> None:
        this.name = name
        this.value = value
        this.minutes = minutes
        this.path = path
        this.domain = domain
        this.secure = secure
        this.httpOnly = httpOnly
        this.sameSite = sameSite

    def applyTo(this, response: Any) -> None:
        response.set_cookie(this.name, this.value, max_age=None if this.minutes is None else this.minutes * 60,
                            path=this.path, domain=this.domain, secure=this.secure, httponly=this.httpOnly,
                            samesite=this.sameSite)


class CookieJar:
    def __init__(this, request: Any = None, defaults: dict[str, Any] | None = None) -> None:
        this.request = request
        this.defaults = {"path": "/", "domain": None, "secure": False, "httpOnly": True, "sameSite": "lax", **(defaults or {})}
        this.queued: dict[str, Cookie] = {}
        this.forgotten: list[Cookie] = []

    def get(this, name: str, default: Any = None) -> Any:
        if name in this.queued:
            return this.queued[name].value
        if this.request is None:
            return default
        return this.request.cookie(name, default)

    def has(this, name: str) -> bool:
        return this.get(name) is not None

    def make(this, name: str, value: str, minutes: int | None = None, **options: Any) -> Cookie:
        settings = {**this.defaults, **options}
        return Cookie(name, value, minutes, settings["path"], settings["domain"], settings["secure"],
                      settings["httpOnly"], settings["sameSite"])

    def forever(this, name: str, value: str, **options: Any) -> Cookie:
        return this.make(name, value, 60 * 24 * 365 * 5, **options)

    def queue(this, name: str | Cookie, value: str = "", minutes: int | None = None, **options: Any) -> "CookieJar":
        cookie = name if isinstance(name, Cookie) else this.make(name, value, minutes, **options)
        this.queued[cookie.name] = cookie
        return this

    def unqueue(this, name: str) -> "CookieJar":
        this.queued.pop(name, None)
        return this

    def forget(this, name: str, **options: Any) -> "CookieJar":
        this.queued.pop(name, None)
        this.forgotten.append(this.make(name, "", -2628000, **options))
        return this

    def hasQueued(this, name: str) -> bool:
        return name in this.queued

    def applyTo(this, response: Any) -> None:
        for cookie in list(this.forgotten) + list(this.queued.values()):
            cookie.applyTo(response)


def parseCookieHeader(header: str | None) -> dict[str, str]:
    if not header:
        return {}
    jar = SimpleCookie()
    try:
        jar.load(header)
    except Exception:
        return {}
    return {name: morsel.value for name, morsel in jar.items()}


class Signer:
    """Sign a value with the app key so a client cannot forge it: value.signature."""

    def __init__(this, key: str) -> None:
        raw = key or ""
        if raw.startswith("base64:"):
            raw = base64.b64decode(raw[7:]).decode("latin-1")
        this.key = raw.encode("utf-8")

    def sign(this, value: str) -> str:
        return f"{value}.{this.signature(value)}"

    def signature(this, value: str) -> str:
        return hmac.new(this.key, value.encode("utf-8"), hashlib.sha256).hexdigest()

    def unsign(this, signed: str | None) -> str | None:
        if not signed or "." not in signed:
            return None
        value, _dot, signature = signed.rpartition(".")
        return value if hmac.compare_digest(this.signature(value), signature) else None

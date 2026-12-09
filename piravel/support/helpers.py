"""Global helpers, the Piravel equivalent of Laravel's helpers.php."""

from __future__ import annotations

from typing import Any, NoReturn


def throw(exception: BaseException) -> NoReturn:
    """`throw(NotFound('...'))`, so a beginner never has to meet `raise`."""
    raise exception


def session(key: str | dict | None = None, default: Any = None) -> Any:
    """session() is the Session; session('key') reads; session({'key': value}) writes."""
    from piravel.foundation.context import context

    current = context().get("session")
    if current is None:
        raise RuntimeError("No session on this request. Sessions run in the `web` middleware group.")
    if key is None:
        return current
    if isinstance(key, dict):
        current.put(key)
        return None
    return current.get(key, default)


def auth(guard: str | None = None) -> Any:
    """auth() is the request's Auth; auth('api') is one guard."""
    from piravel.auth import currentAuth

    scope = currentAuth()
    return scope.guard(guard) if guard else scope


def cookie(name: str | None = None, value: str | None = None, minutes: int | None = None) -> Any:
    from piravel.foundation.context import context
    from piravel.http.cookies import CookieJar

    jar = context().get("cookies")
    if jar is None:
        jar = CookieJar(context().request)
        context().set("cookies", jar)
    if name is None:
        return jar
    if value is None:
        return jar.get(name)
    return jar.make(name, value, minutes)


def csrf_token() -> str:
    from piravel.foundation.context import context

    current = context().get("session")
    return current.token() if current is not None else ""


def csrf_field() -> str:
    return f'<input type="hidden" name="_token" value="{csrf_token()}">'


def method_field(method: str) -> str:
    return f'<input type="hidden" name="_method" value="{method.upper()}">'


def old(key: str | None = None, default: Any = None) -> Any:
    from piravel.foundation.context import context

    current = context().get("session")
    return current.getOldInput(key, default) if current is not None else default


def bcrypt(value: str) -> str:
    """Laravel's bcrypt() helper: a hash with the configured driver."""
    from piravel_auth import Hash

    return Hash.make(value)


def back(fallback: str = "/", status: int = 302) -> Any:
    from piravel.http.response import back as redirectBack

    return redirectBack(fallback, status)


def route(name: str, params: dict | Any = None) -> str:
    from piravel.routing import Route

    if params is not None and not isinstance(params, dict):
        key = getattr(params, "getRouteKey", lambda: getattr(params, "id", params))()
        definition = Route.router.byName(name)
        import re

        match = re.search(r"\{(\w+)\}", definition.uri) if definition else None
        params = {match.group(1): key} if match else {}
    return Route.router.url(name, params)


def url(path: str = "") -> str:
    from piravel.support.config import config

    base = str(config("app.url") or "").rstrip("/")
    return f"{base}/{path.lstrip('/')}" if path else base


def class_basename(value: Any) -> str:
    """The class name without its module: class_basename(comment.commentable) is 'Post'."""
    target = value if isinstance(value, type) else type(value)
    return target.__name__

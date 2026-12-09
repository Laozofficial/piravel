"""Global helpers, the Venom equivalent of Laravel's helpers.php."""

from __future__ import annotations

from typing import Any, NoReturn


def throw(exception: BaseException) -> NoReturn:
    """`throw(NotFound('...'))`, so a beginner never has to meet `raise`."""
    raise exception


def session(key: str | dict | None = None, default: Any = None) -> Any:
    """session() is the Session; session('key') reads; session({'key': value}) writes."""
    from venom.foundation.context import context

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
    from venom.auth import currentAuth

    scope = currentAuth()
    return scope.guard(guard) if guard else scope


def cookie(name: str | None = None, value: str | None = None, minutes: int | None = None) -> Any:
    from venom.foundation.context import context
    from venom.http.cookies import CookieJar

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
    from venom.foundation.context import context

    current = context().get("session")
    return current.token() if current is not None else ""


def csrf_field() -> str:
    return f'<input type="hidden" name="_token" value="{csrf_token()}">'


def method_field(method: str) -> str:
    return f'<input type="hidden" name="_method" value="{method.upper()}">'


def old(key: str | None = None, default: Any = None) -> Any:
    from venom.foundation.context import context

    current = context().get("session")
    return current.getOldInput(key, default) if current is not None else default


def bcrypt(value: str) -> str:
    """Laravel's bcrypt() helper: a hash with the configured driver."""
    from venom_auth import Hash

    return Hash.make(value)


def back(fallback: str = "/", status: int = 302) -> Any:
    from venom.http.response import back as redirectBack

    return redirectBack(fallback, status)


def route(name: str, params: dict | Any = None) -> str:
    from venom.routing import Route

    if params is not None and not isinstance(params, dict):
        key = getattr(params, "getRouteKey", lambda: getattr(params, "id", params))()
        definition = Route.router.byName(name)
        import re

        match = re.search(r"\{(\w+)\}", definition.uri) if definition else None
        params = {match.group(1): key} if match else {}
    return Route.router.url(name, params)


def url(path: str = "") -> str:
    from venom.support.config import config

    base = str(config("app.url") or "").rstrip("/")
    return f"{base}/{path.lstrip('/')}" if path else base


def class_basename(value: Any) -> str:
    """The class name without its module: class_basename(comment.commentable) is 'Post'."""
    target = value if isinstance(value, type) else type(value)
    return target.__name__


# URLs ------------------------------------------------------------------------------------------------

def asset(path: str) -> str:
    """The URL of a file in public/. ASSET_URL (app.asset_url) wins when set, so assets can come from a CDN."""
    from venom.support.config import config

    base = str(config("app.asset_url") or config("app.url") or "").rstrip("/")
    return f"{base}/{path.lstrip('/')}"


def to_route(name: str, params: dict | Any = None, status: int = 302) -> Any:
    """A redirect to a named route: `return to_route('posts.show', {'post': post.id})`."""
    from venom.http.response import Redirector

    return Redirector().route(name, params, status)


# Paths -----------------------------------------------------------------------------------------------

def _application() -> Any:
    from venom.foundation.application import Application

    return Application.current()


def base_path(path: str = "") -> str:
    """The project's root folder, or a path inside it."""
    return str(_application().path(path) if path else _application().basePath)


def app_path(path: str = "") -> str:
    return str(_application().appPath(path) if path else _application().appPath())


def config_path(path: str = "") -> str:
    return str(_application().configPath(path) if path else _application().configPath())


def database_path(path: str = "") -> str:
    return str(_application().databasePath(path) if path else _application().databasePath())


def lang_path(path: str = "") -> str:
    return str(_application().path("lang", path) if path else _application().path("lang"))


def public_path(path: str = "") -> str:
    return str(_application().publicPath(path) if path else _application().publicPath())


def resource_path(path: str = "") -> str:
    return str(_application().resourcePath(path) if path else _application().resourcePath())


def storage_path(path: str = "") -> str:
    return str(_application().storagePath(path) if path else _application().storagePath())


# The application and the request ---------------------------------------------------------------------

def app() -> Any:
    """The Application: app().storagePath('logs'), app().basePath, app().isLocale('en')."""
    return _application()


def request(key: str | None = None, default: Any = None) -> Any:
    """request() is the current request; request('email') reads one input."""
    from venom.foundation.context import context

    current = context().request
    if key is None:
        return current
    return current.input(key, default) if current is not None else default


# Values ----------------------------------------------------------------------------------------------

def blank(value: Any) -> bool:
    """True for None, a string of only whitespace and an empty collection. 0 and False are not blank."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (bool, int, float)):
        return False
    if hasattr(value, "isEmpty"):
        return bool(value.isEmpty())
    try:
        return len(value) == 0
    except TypeError:
        return False


def filled(value: Any) -> bool:
    """The opposite of blank."""
    return not blank(value)


def value(target: Any, *arguments: Any) -> Any:
    """The value itself, or what it returns when it is callable."""
    return target(*arguments) if callable(target) else target


def with_(target: Any, callback: Any = None) -> Any:
    """The value, or what the callback returns when given it. Named with_ because `with` is a keyword."""
    return callback(target) if callback is not None else target


class _Optional:
    """What optional() wraps None in: every attribute, call and item of it is None too."""

    def __init__(this, target: Any) -> None:
        this._target = target

    def __getattr__(this, name: str) -> Any:
        return None if this._target is None else getattr(this._target, name, None)

    def __getitem__(this, key: Any) -> Any:
        if this._target is None:
            return None
        try:
            return this._target[key]
        except (KeyError, IndexError, TypeError):
            return None

    def __bool__(this) -> bool:
        return this._target is not None


def optional(target: Any, callback: Any = None) -> Any:
    """optional(user).address reads an attribute without failing when user is None.
    With a callback, it runs only when the value is not None."""
    if callback is not None:
        return None if target is None else callback(target)
    return _Optional(target)


class _HigherOrderTap:
    """tap(value) without a callback: call any method on it and get the value back, not the method's result."""

    def __init__(this, target: Any) -> None:
        this._target = target

    def __getattr__(this, name: str) -> Any:
        method = getattr(this._target, name)

        def call(*arguments: Any, **keywords: Any) -> Any:
            method(*arguments, **keywords)
            return this._target

        return call


def tap(target: Any, callback: Any = None) -> Any:
    """Run the callback with the value, then return the value: `return tap(user, lambda user: user.save())`."""
    if callback is None:
        return _HigherOrderTap(target)
    callback(target)
    return target


def retry(times: int | list[int], callback: Any, sleepMilliseconds: int | Any = 0, when: Any = None) -> Any:
    """Run the callback until it stops raising, at most `times` attempts, and return what it returns.

    The callback receives the attempt number, from 1. `times` may be a list of waits in
    milliseconds, one per retry. `sleepMilliseconds` may be a function of the attempt. `when`
    decides from the exception whether to try again; the last exception is raised."""
    import time

    waits = list(times) if isinstance(times, (list, tuple)) else None
    attempts = len(waits) + 1 if waits is not None else int(times)
    attempt = 0
    while True:
        attempt += 1
        try:
            return callback(attempt)
        except Exception as error:  # noqa: BLE001  (any exception may be worth another try)
            if attempt >= attempts or (when is not None and not when(error)):
                raise
            if waits is not None:
                wait = waits[attempt - 1]
            else:
                wait = sleepMilliseconds(attempt, error) if callable(sleepMilliseconds) else sleepMilliseconds
            if wait:
                time.sleep(wait / 1000)


def rescue(callback: Any, rescueValue: Any = None, report: Any = True) -> Any:
    """Run the callback; when it raises, report the exception and return the rescue value instead.
    The rescue value may be a function of the exception. `report` may be a function of it too."""
    try:
        return callback()
    except Exception as error:  # noqa: BLE001  (rescue is for catching anything)
        shouldReport = report(error) if callable(report) else report
        if shouldReport:
            globals()["report"](error)
        return rescueValue(error) if callable(rescueValue) else rescueValue


def report(exception: BaseException | str) -> None:
    """Send an exception to the log, as an unhandled one would be, and carry on."""
    from venom.log import Log

    if isinstance(exception, str):
        Log.error(exception)
        return
    Log.error(f"{type(exception).__name__}: {exception}", {"exception": exception})


def info(message: Any, context: dict[str, Any] | None = None) -> None:
    """Write an info message to the log."""
    from venom.log import Log

    Log.info(message, context)


def logger(message: Any = None, context: dict[str, Any] | None = None) -> Any:
    """logger('message') writes a debug message; logger() returns the Log facade."""
    from venom.log import Log

    if message is None:
        return Log
    Log.debug(message, context)
    return None

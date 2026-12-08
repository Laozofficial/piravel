"""The `ctx` namespace: every injectable piece of the framework behind one word.

    from piravel import ctx

    def store(this, request: ctx.Request, auth: ctx.Auth):
        ...

Autocomplete on `ctx.` is the tour of the framework. Each name here is a type a
controller action can ask for by annotation. The implementations land one by
one; the names are fixed now so generated code and docs can rely on them.
"""

from piravel.foundation.context import Context
from piravel.http.request import Request

__all__ = [
    "Auth",
    "Cache",
    "Config",
    "Context",
    "Cookies",
    "Db",
    "Events",
    "Files",
    "Gate",
    "Log",
    "Mail",
    "Params",
    "Queue",
    "Redirect",
    "Request",
    "Response",
    "Session",
    "Storage",
    "Url",
    "Validator",
    "View",
]


class _Injectable:
    """Marker base for everything resolvable from a Context by type hint."""

    @classmethod
    def resolvable(cls) -> bool:
        return cls.resolve is not _Injectable.resolve

    @classmethod
    def resolve(cls, context: Context):
        raise NotImplementedError(f"ctx.{cls.__name__} is not implemented yet.")


class Response(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from piravel.http.response import ResponseFactory

        return ResponseFactory()


class Auth(_Injectable):
    """The request's auth: `auth.user()`, `auth.attempt(...)`, `auth.guard('api')`."""

    @classmethod
    def resolve(cls, context: Context):
        from piravel.auth import currentAuth

        return currentAuth()


class Gate(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from piravel_auth.manager import manager

        return manager.gate


class Session(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        session = context.get("session")
        if session is None:
            raise RuntimeError("No session on this request. Sessions run in the `web` middleware group; "
                               "routes/api.py has none.")
        return session


class Cookies(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from piravel.http.cookies import CookieJar

        jar = context.get("cookies")
        if jar is None:
            jar = CookieJar(context.request)
            context.set("cookies", jar)
        return jar


class Params(_Injectable): ...
class Files(_Injectable): ...
class View(_Injectable): ...


class Redirect(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from piravel.http.response import Redirector

        return Redirector()


class Validator(_Injectable): ...
class Url(_Injectable): ...
class Db(_Injectable): ...
class Cache(_Injectable): ...
class Log(_Injectable): ...
class Config(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from piravel.support.config import ConfigRepository

        return ConfigRepository()

class Events(_Injectable): ...
class Queue(_Injectable): ...
class Mail(_Injectable): ...
class Storage(_Injectable): ...

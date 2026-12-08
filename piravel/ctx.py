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


class Response(_Injectable): ...
class Auth(_Injectable): ...
class Gate(_Injectable): ...
class Session(_Injectable): ...
class Cookies(_Injectable): ...
class Params(_Injectable): ...
class Files(_Injectable): ...
class View(_Injectable): ...
class Redirect(_Injectable): ...
class Validator(_Injectable): ...
class Url(_Injectable): ...
class Db(_Injectable): ...
class Cache(_Injectable): ...
class Log(_Injectable): ...
class Config(_Injectable): ...
class Events(_Injectable): ...
class Queue(_Injectable): ...
class Mail(_Injectable): ...
class Storage(_Injectable): ...

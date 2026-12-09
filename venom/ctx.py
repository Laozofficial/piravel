"""The `ctx` namespace: every injectable piece of the framework behind one word.

    from venom import ctx

    def store(this, request: ctx.Request, auth: ctx.Auth):
        ...

Autocomplete on `ctx.` is the tour of the framework. Each name here is a type a
controller action can ask for by annotation. A ctx type and its facade reach the
same object, so `log: ctx.Log` and `from venom import Log` log to the same place,
and a fake set with `Log.fake()` is what the injected one uses too.
"""

from venom.foundation.context import Context
from venom.http.request import Request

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
        from venom.http.response import ResponseFactory

        return ResponseFactory()


class Auth(_Injectable):
    """The request's auth: `auth.user()`, `auth.attempt(...)`, `auth.guard('api')`."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.auth import currentAuth

        return currentAuth()


class Gate(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from venom_auth.manager import manager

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
        from venom.http.cookies import CookieJar

        jar = context.get("cookies")
        if jar is None:
            jar = CookieJar(context.request)
            context.set("cookies", jar)
        return jar


class Params(_Injectable):
    """The route's parameters: params.get('post'), params['post'], params.all()."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.ctx_services import RouteParams

        request = context.request
        return RouteParams(request.routeParams if request is not None else {})


class Files(_Injectable):
    """The request's uploads: files.get('avatar'), files.has('avatar'), files.all()."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.ctx_services import UploadedFiles

        return UploadedFiles(context.request)


class View(_Injectable):
    """views.make('posts.show', {...}), views.exists(name), views.first([...]), views.share(key, value)."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.ctx_services import ViewFactory

        return ViewFactory()


class Redirect(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from venom.http.response import Redirector

        return Redirector()


class Validator(_Injectable):
    """validators.make(data, rules) to run yourself, validators.validate(data, rules) to raise on failure."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.ctx_services import ValidatorFactory

        return ValidatorFactory()


class Url(_Injectable):
    """urls.to(path), urls.route(name, params), urls.asset(path), urls.current(), urls.full(), urls.previous()."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.routing.url_generator import UrlGenerator

        return UrlGenerator()


class Db(_Injectable):
    """The DB facade: db.select(sql, bindings), db.table('posts'), db.transaction(...)."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.database.raw import DB

        return DB


class Cache(_Injectable):
    """The Cache facade: cache.get(key), cache.remember(key, seconds, callback), cache.store('redis')."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.cache import Cache as CacheFacade

        return CacheFacade


class Log(_Injectable):
    """The Log facade: log.info(message, context), log.channel('slack')."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.log import Log as LogFacade

        return LogFacade


class Config(_Injectable):
    @classmethod
    def resolve(cls, context: Context):
        from venom.support.config import ConfigRepository

        return ConfigRepository()


class Events(_Injectable):
    """The Event facade: events.dispatch(OrderShipped(order)), events.listen(...)."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.events import Event

        return Event


class Queue(_Injectable):
    """The Queue facade: queue.push(job), queue.later(seconds, job), queue.connection('redis')."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.queue import Queue as QueueFacade

        return QueueFacade


class Mail(_Injectable):
    """The Mail facade: mail.to(user).send(Welcome(user))."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.mail import Mail as MailFacade

        return MailFacade


class Storage(_Injectable):
    """The Storage facade: storage.disk('public').put(path, contents)."""

    @classmethod
    def resolve(cls, context: Context):
        from venom.storage import Storage as StorageFacade

        return StorageFacade

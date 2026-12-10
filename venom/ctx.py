"""The `ctx` namespace: every injectable piece of the framework behind one word.

    from venom import ctx

    def store(this, request: ctx.Request, auth: ctx.Auth):
        ...

Autocomplete on `ctx.` is the tour of the framework. Each name here is a type a
controller action can ask for by annotation. A ctx type and its facade reach the
same object, so `log: ctx.Log` and `from venom import Log` log to the same place,
and a fake set with `Log.fake()` is what the injected one uses too.
"""

from typing import TYPE_CHECKING

from venom.foundation.context import Context
from venom.http.request import Request

if TYPE_CHECKING:
    # Editors and type checkers see each ctx name as the object it injects, so
    # `auth: ctx.Auth` autocompletes auth.user(), auth.check(), auth.attempt(...).
    from venom.cache import Cache as _CacheFacade
    from venom.ctx_services import RouteParams as Params
    from venom.ctx_services import UploadedFiles as Files
    from venom.ctx_services import ValidatorFactory as Validator
    from venom.ctx_services import ViewFactory as View
    from venom.database.raw import DB as _DbFacade
    from venom.encryption import Crypt as _CryptFacade
    from venom.events import Event as _EventFacade
    from venom.http.cookies import CookieJar as Cookies
    from venom.http.response import Redirector as Redirect
    from venom.http.response import ResponseFactory as Response
    from venom.log import Log as _LogFacade
    from venom.mail import Mail as _MailFacade
    from venom.queue import Queue as _QueueFacade
    from venom.routing.url_generator import UrlGenerator as Url
    from venom.session.store import Session
    from venom.storage import Storage as _StorageFacade
    from venom.support.config import ConfigRepository as Config
    from venom_auth.access import Gate
    from venom_auth.manager import RequestAuth as _RequestAuth

    from venom.auth.user_type import CurrentUser as _CurrentUser

    class Auth(_RequestAuth):
        """The request's auth, with user() typed as the app's User model."""

        def user(this) -> _CurrentUser | None: ...

    # The facades are injected as the facade class itself.
    Cache = type[_CacheFacade]
    Crypt = type[_CryptFacade]
    Db = type[_DbFacade]
    Events = type[_EventFacade]
    Log = type[_LogFacade]
    Mail = type[_MailFacade]
    Queue = type[_QueueFacade]
    Storage = type[_StorageFacade]
else:
    from venom.ctx_markers import (  # noqa: F401
        Auth, Cache, Config, Crypt, Cookies, Db, Events, Files, Gate, Log, Mail, Params, Queue, Redirect,
        Response, Session, Storage, Url, Validator, View, _Injectable,
    )

__all__ = [
    "Auth",
    "Cache",
    "Config",
    "Context",
    "Crypt",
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

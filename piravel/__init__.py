"""Piravel: Laravel for people who have never written Python.

The framework is importable from this one module: `from piravel import Route, view, Auth`.
The database is not part of it. Models, migrations, seeders and factories come from the ORM
the app chose, under that ORM's own name (`from snakeorm import Model`), so any ORM can take
its place (docs/design.md, section 16).
"""

from piravel_validation import (
    ImplicitRule,
    MessageBag,
    Password,
    Rule,
    UploadedFile,
    ValidationException,
    ValidationRule,
    Validator,
)
from piravel_auth import (
    Authenticatable,
    AuthenticationException,
    AuthorizationException,
    Gate,
    Hash,
    MustVerifyEmail,
    Password,
    Policy,
    Socialite,
)

from piravel import ctx
from piravel.auth import Auth
from piravel.cache import Cache, cache
from piravel.cache.limiter import Limit, RateLimiter
from piravel.queue import Bus, Job, Queue, dispatch, dispatchSync
from piravel.storage import Storage
from piravel.notifications import AnonymousNotifiable, MailMessage, Notifiable, Notification
from piravel.contracts import ShouldBeUnique, ShouldBroadcast, ShouldQueue
from piravel.events import Dispatchable, Event, event
from piravel.console import Command
from piravel.console.artisan import Artisan
from piravel.console.scheduling import Schedule
from piravel.support.arr import Arr, collect, data_fill, data_forget, data_get, data_set, head, last
from piravel.support.carbon import Carbon, now, today
from piravel.support.str import Str, Stringable
from piravel.translation import Lang, __, trans, trans_choice
from piravel.support.collection import Collection
from piravel.database.raw import DB
from piravel.foundation.application import Application
from piravel.foundation.context import Context, context
from piravel.foundation.controller import Controller
from piravel.foundation.provider import ServiceProvider
from piravel.http.client import Http
from piravel.http.resources import AnonymousResourceCollection, JsonResource, MissingValue, ResourceCollection
from piravel.http.exceptions import HttpException, abort, abortIf, abortUnless
from piravel.http.middleware import Middleware
from piravel.http.request import Request
from piravel.log import Log
from piravel.mail import Address, Attachment, Content, Envelope, Headers, Mail, Mailable
from piravel.validation import FormRequest, validator
from piravel.http.response import Response, redirect, response
from piravel.routing import Route
from piravel.session import Session
from piravel.support.config import config
from piravel.support.decorators import private, protected, public
from piravel.support.env import env
from piravel.support.helpers import (
    auth,
    back,
    bcrypt,
    class_basename,
    cookie,
    csrf_field,
    csrf_token,
    method_field,
    old,
    route,
    session,
    throw,
    url,
)
from piravel.view import Blade, View, view

# Sanctum and Passport keep their tokens through SnakeORM models, so they load on first use and
# an app on another ORM never imports them.
_TOKEN_NAMES = {"HasApiTokens", "HasPassportTokens", "Passport", "Sanctum"}

# The names that moved to the ORM package. `from piravel import Model` says where they went.
_ORM_NAMES = {
    "Attribute", "BelongsTo", "BelongsToMany", "Blueprint", "Factory", "HasFactory", "HasMany",
    "HasManyThrough", "HasOne", "HasOneThrough", "Migration", "Migrator", "Model", "ModelNotFound",
    "MorphedByMany", "MorphMany", "MorphOne", "MorphTo", "MorphToMany", "Pivot", "Relation", "Schema", "Scope",
    "Seeder", "Sequence", "SoftDeletes", "fake",
}


def __getattr__(name: str):
    if name in _TOKEN_NAMES:
        import piravel_auth

        if name == "Passport":
            import piravel.auth.passport_routes  # noqa: F401  (adds Passport.routes())
        value = getattr(piravel_auth, name)
        globals()[name] = value
        return value
    if name in _ORM_NAMES:
        raise ImportError(
            f"{name} is not part of piravel: it comes from the ORM. With SnakeORM, Piravel's default, write "
            f"`from snakeorm import {name}` (pip install \"piravel[snakeorm]\"). Any other ORM works the same "
            f"way, under its own name (docs/design.md, section 16). Without an ORM, `from piravel import DB` "
            f"still runs raw SQL: DB.select('select * from users where id = ?', [1]).")
    raise AttributeError(f"module 'piravel' has no attribute {name!r}")


__version__ = "0.0.1"

__all__ = [
    "FormRequest", "ImplicitRule", "MessageBag", "Password", "Rule", "UploadedFile", "ValidationException",
    "ValidationRule", "Validator", "validator",
    "Address", "Attachment", "Content", "Envelope", "Headers", "Log", "Mail", "Mailable",
    "Dispatchable", "Event", "ShouldBeUnique", "ShouldBroadcast", "ShouldQueue", "event",
    "Cache", "Limit", "RateLimiter", "cache",
    "Bus", "Job", "Queue", "dispatch", "dispatchSync",
    "Storage",
    "AnonymousNotifiable", "MailMessage", "Notifiable", "Notification",
    "Application",
    "Artisan",
    "Schedule",
    "Http",
    "JsonResource",
    "ResourceCollection",
    "AnonymousResourceCollection",
    "MissingValue",
    "Arr",
    "collect",
    "data_fill",
    "data_forget",
    "data_get",
    "data_set",
    "head",
    "last",
    "class_basename",
    "Carbon",
    "now",
    "today",
    "Str",
    "Stringable",
    "Lang",
    "__",
    "trans",
    "trans_choice",
    "Auth",
    "Authenticatable",
    "AuthenticationException",
    "AuthorizationException",
    "Blade",
    "Collection",
    "Command",
    "Context",
    "Controller",
    "DB",
    "Gate",
    "Hash",
    "HttpException",
    "Middleware",
    "MustVerifyEmail",
    "Password",
    "Policy",
    "Request",
    "Response",
    "Route",
    "ServiceProvider",
    "Session",
    "Socialite",
    "View",
    "abort",
    "abortIf",
    "abortUnless",
    "auth",
    "back",
    "bcrypt",
    "config",
    "context",
    "cookie",
    "csrf_field",
    "csrf_token",
    "ctx",
    "env",
    "method_field",
    "old",
    "private",
    "protected",
    "public",
    "redirect",
    "response",
    "route",
    "session",
    "throw",
    "url",
    "view",
]

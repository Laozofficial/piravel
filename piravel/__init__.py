"""Piravel: Laravel for people who have never written Python.

Everything a project needs is importable from this one module, so a generated
file never needs more than `from piravel import ...`.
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
    HasApiTokens,
    HasPassportTokens,
    Hash,
    MustVerifyEmail,
    Passport,
    Password,
    Policy,
    Sanctum,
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
from piravel.database.factories import Factory, HasFactory, Sequence, fake
from piravel.support.arr import Arr, collect, data_fill, data_forget, data_get, data_set, head, last
from piravel.support.carbon import Carbon, now, today
from piravel.support.str import Str, Stringable
from piravel.translation import Lang, __, trans, trans_choice
from piravel.database import (
    DB,
    Attribute,
    BelongsTo,
    BelongsToMany,
    Blueprint,
    Collection,
    HasMany,
    HasManyThrough,
    HasOne,
    HasOneThrough,
    Migration,
    Model,
    ModelNotFound,
    MorphedByMany,
    MorphMany,
    MorphOne,
    MorphTo,
    MorphToMany,
    Relation,
    Schema,
    Scope,
    Seeder,
    SoftDeletes,
)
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

import piravel.auth.passport_routes  # noqa: E402,F401  (adds Passport.routes())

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
    "Factory",
    "HasFactory",
    "Sequence",
    "fake",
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
    "Attribute",
    "Auth",
    "Authenticatable",
    "AuthenticationException",
    "AuthorizationException",
    "BelongsTo",
    "BelongsToMany",
    "Blade",
    "Blueprint",
    "Collection",
    "Command",
    "Context",
    "Controller",
    "DB",
    "Gate",
    "HasApiTokens",
    "HasMany",
    "HasManyThrough",
    "HasOne",
    "HasOneThrough",
    "HasPassportTokens",
    "Hash",
    "HttpException",
    "Middleware",
    "Migration",
    "Model",
    "ModelNotFound",
    "MorphedByMany",
    "MorphMany",
    "MorphOne",
    "MorphTo",
    "MorphToMany",
    "MustVerifyEmail",
    "Passport",
    "Password",
    "Policy",
    "Relation",
    "Request",
    "Response",
    "Route",
    "Sanctum",
    "Schema",
    "Scope",
    "Seeder",
    "ServiceProvider",
    "Session",
    "Socialite",
    "SoftDeletes",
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

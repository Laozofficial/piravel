"""Piravel: Laravel for people who have never written Python.

Everything a project needs is importable from this one module, so a generated
file never needs more than `from piravel import ...`.
"""

from piravel import ctx
from piravel.console import Command
from piravel.console.artisan import Artisan
from piravel.database import (
    DB,
    Attribute,
    BelongsTo,
    BelongsToMany,
    Blueprint,
    Collection,
    HasMany,
    HasOne,
    Migration,
    Model,
    ModelNotFound,
    Schema,
    Scope,
    Seeder,
    SoftDeletes,
)
from piravel.foundation.application import Application
from piravel.foundation.provider import ServiceProvider
from piravel.foundation.context import Context, context
from piravel.foundation.controller import Controller
from piravel.http.request import Request
from piravel.http.response import Response, redirect, response
from piravel.routing import Route
from piravel.support.config import config
from piravel.support.decorators import private, protected, public
from piravel.support.env import env
from piravel.support.helpers import throw
from piravel.view import Blade, View, view

__version__ = "0.0.1"

__all__ = [
    "Application",
    "Artisan",
    "Attribute",
    "BelongsTo",
    "BelongsToMany",
    "Blade",
    "Blueprint",
    "Collection",
    "Command",
    "Context",
    "Controller",
    "DB",
    "HasMany",
    "HasOne",
    "Migration",
    "Model",
    "ModelNotFound",
    "Request",
    "Response",
    "Route",
    "Schema",
    "Scope",
    "Seeder",
    "ServiceProvider",
    "SoftDeletes",
    "View",
    "config",
    "context",
    "ctx",
    "env",
    "private",
    "protected",
    "public",
    "redirect",
    "response",
    "throw",
    "view",
]

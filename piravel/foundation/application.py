"""The application: knows the project folder, loads its routes, and serves them.

    app = Application(basePath)
    asgi = app.asgi()        # hand this to uvicorn

Route files are ordinary Python executed once at boot. routes/web.py registers
as-is; routes/api.py is wrapped in a group with the /api prefix and the `api`
middleware name, exactly as Laravel's RouteServiceProvider does.
"""

from __future__ import annotations

import importlib
import inspect
import os
import runpy
import sys
import traceback
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request as StarletteRequest
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount
from starlette.routing import Route as StarletteRoute
from starlette.staticfiles import StaticFiles

from snakeorm import DB, Model, ModelNotFound

from piravel.foundation.context import Context
from piravel.http.request import Request
from piravel.routing.route import Route, RouteDefinition
from piravel.support.config import config, loadDefaults, loadFromFolder
from piravel.support.env import loadEnv
from piravel.view import setViewPaths


class Application:
    def __init__(this, basePath: str | os.PathLike) -> None:
        this.basePath = Path(basePath).resolve()
        this.booted = False


    def path(this, *parts: str) -> Path:
        return this.basePath.joinpath(*parts)

    def appPath(this, *parts: str) -> Path:
        return this.path("app", *parts)

    def routesPath(this, *parts: str) -> Path:
        return this.path("routes", *parts)

    def databasePath(this, *parts: str) -> Path:
        return this.path("database", *parts)

    def resourcePath(this, *parts: str) -> Path:
        return this.path("resources", *parts)

    def configPath(this, *parts: str) -> Path:
        return this.path("config", *parts)

    def publicPath(this, *parts: str) -> Path:
        return this.path("public", *parts)

    def storagePath(this, *parts: str) -> Path:
        return this.path("storage", *parts)


    def boot(this) -> "Application":
        if this.booted:
            return this
        loadEnv(this.path(".env"))
        loadDefaults()
        loadFromFolder(this.configPath())
        if str(this.basePath) not in sys.path:
            sys.path.insert(0, str(this.basePath))
        this._forgetOtherProjects()
        this._configureDatabase()
        setViewPaths([this.resourcePath("views")], this.storagePath("framework", "views"))
        Route.router.reset()
        this.providers = this._loadProviders()
        for provider in this.providers:
            provider.register()
        this._loadRoutes()
        for provider in this.providers:
            provider.boot()
        this.booted = True
        return this

    def _configureDatabase(this) -> None:
        """config/database.py in, DB.connection() out. A relative SQLite path is inside the project."""
        settings = config("database")
        if not isinstance(settings, dict) or not settings.get("connections"):
            settings = {"default": "sqlite", "connections": {"sqlite": {"driver": "sqlite", "database": "database/database.sqlite"}}}
        connections = {}
        for name, options in settings["connections"].items():
            options = dict(options)
            if options.get("driver") == "sqlite":
                database = str(options.get("database", "database/database.sqlite"))
                if database != ":memory:" and not Path(database).is_absolute():
                    options["database"] = str(this.path(database))
            connections[name] = options
        DB.purge()
        DB.configure({**settings, "connections": connections})

    def _forgetOtherProjects(this) -> None:
        """Drop cached project packages (app, config, ...) that were imported from another folder,
        so two applications can boot in one process, as the test runner does."""
        projectPackages = ("app", "bootstrap", "config", "database", "routes", "public", "tests")
        for moduleName, module in list(sys.modules.items()):
            topLevel = moduleName.split(".", 1)[0]
            if topLevel not in projectPackages:
                continue
            moduleFile = getattr(module, "__file__", None)
            if moduleFile and this.basePath in Path(moduleFile).resolve().parents:
                continue
            del sys.modules[moduleName]
        importlib.invalidate_caches()

    def _loadProviders(this) -> list:
        """bootstrap/providers.py lists dotted class paths, in load order."""
        listing = this.path("bootstrap", "providers.py")
        if not listing.is_file():
            return []
        namespace = runpy.run_path(str(listing), run_name="bootstrap.providers")
        providers = []
        for dotted in namespace.get("providers", []):
            providers.append(_importProvider(dotted)(this))
        return providers

    def _loadRoutes(this) -> None:
        web = this.routesPath("web.py")
        api = this.routesPath("api.py")
        if web.is_file():
            runpy.run_path(str(web), run_name="routes.web")
        if api.is_file():
            with Route.prefix("api").middleware("api").group():
                runpy.run_path(str(api), run_name="routes.api")


    def asgi(this) -> Starlette:
        this.boot()
        routes = [
            StarletteRoute(route.uri, this._endpoint(route), methods=route.methods, name=route.routeName)
            for route in Route.router.routes
        ]
        # Files in public/ are served as they are, the way a web server would in front of Laravel.
        if this.publicPath().is_dir():
            routes.append(Mount("/", StaticFiles(directory=str(this.publicPath()), check_dir=False), name="public"))
        if Route.router.fallbackAction is not None:
            fallback = RouteDefinition(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"], "/{path:path}",
                                       Route.router.fallbackAction)
            routes.append(StarletteRoute(fallback.uri, this._endpoint(fallback), methods=fallback.methods))
        return Starlette(debug=bool(config("app.debug")), routes=routes,
                         exception_handlers={404: this._notFound, 405: this._notFound,
                                             Exception: this._serverError})

    def _endpoint(this, route: RouteDefinition):
        async def endpoint(incoming: StarletteRequest) -> Response:
            body = await incoming.body()
            request = Request(incoming.scope, body, incoming.path_params)
            with Context(request) as requestContext:
                requestContext.set("route", route)
                try:
                    result = await run_in_threadpool(this._invoke, route, request, requestContext)
                except ModelNotFound as missing:
                    return await this._notFound(incoming, missing)
            return _toResponse(result)

        return endpoint

    def _invoke(this, route: RouteDefinition, request: Request, context: Context) -> Any:
        handler, _controller = _resolveAction(route.action)
        kwargs = _injectArguments(handler, request, context)
        return handler(**kwargs)

    async def _notFound(this, incoming: StarletteRequest, error: Exception) -> Response:
        status = getattr(error, "status_code", 404)
        message = "Not Found" if status == 404 else "Method Not Allowed"
        if isinstance(error, ModelNotFound) and config("app.debug"):
            message = str(error)
        if "application/json" in incoming.headers.get("accept", ""):
            return JSONResponse({"message": message}, status_code=status)
        return HTMLResponse(f"<h1>{status} {message}</h1>", status_code=status)

    async def _serverError(this, incoming: StarletteRequest, error: Exception) -> Response:
        if config("app.debug"):
            text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
            return PlainTextResponse(text, status_code=500)
        if "application/json" in incoming.headers.get("accept", ""):
            return JSONResponse({"message": "Server Error"}, status_code=500)
        return HTMLResponse("<h1>500 Server Error</h1>", status_code=500)


def _importProvider(dotted: str) -> type:
    """'app.Providers.AppServiceProvider' names a class the Laravel way. In Python that is the
    class AppServiceProvider inside the module app/Providers/AppServiceProvider.py, or a class
    re-exported from the app.Providers package. Both are accepted."""
    className = dotted.rsplit(".", 1)[-1]
    try:
        module = importlib.import_module(dotted)
        providerClass = getattr(module, className, None)
    except ModuleNotFoundError:
        packagePath = dotted.rsplit(".", 1)[0]
        module = importlib.import_module(packagePath)
        providerClass = getattr(module, className, None)
    if providerClass is None:
        raise ImportError(
            f"bootstrap/providers.py names {dotted}, but no class {className} was found there. "
            f"Expected app/{dotted.split('.', 1)[-1].replace('.', '/')}.py to define class {className}.")
    return providerClass


def _resolveAction(action: Any) -> tuple[Any, Any]:
    if isinstance(action, (list, tuple)) and len(action) == 2:
        controller, method = action
        instance = controller() if isinstance(controller, type) else controller
        handler = getattr(instance, method, None)
        if handler is None:
            raise AttributeError(
                f"{type(instance).__name__} has no action named \"{method}\". "
                f"Add `def {method}(this, ...):` to the controller or fix the route.")
        return handler, instance
    if callable(action):
        return action, None
    raise TypeError(f"Route action must be a callable or [Controller, 'method'], got {action!r}.")


def _injectArguments(handler: Any, request: Request, context: Context) -> dict[str, Any]:
    from piravel import ctx

    kwargs: dict[str, Any] = {}
    try:
        signature = inspect.signature(handler)
    except (TypeError, ValueError):
        return kwargs
    for name, param in signature.parameters.items():
        if name == "this":
            continue
        annotation = param.annotation
        if annotation is Request or annotation is ctx.Request or name == "request":
            kwargs[name] = request
        elif annotation is Context or annotation is ctx.Context or name in ("context", "c"):
            kwargs[name] = context
        elif name in request.routeParams and isinstance(annotation, type) and issubclass(annotation, Model):
            # Route model binding: `def show(this, post: Post)` for /posts/{post} loads the Post or 404s
            kwargs[name] = _bindModel(annotation, name, request.routeParams[name])
        elif name in request.routeParams:
            kwargs[name] = request.routeParams[name]
        elif isinstance(annotation, type) and issubclass(annotation, ctx._Injectable) and annotation.resolvable():
            kwargs[name] = annotation.resolve(context)
        elif param.default is not inspect.Parameter.empty:
            continue
        else:
            raise TypeError(
                f"Cannot resolve parameter \"{name}\" for {getattr(handler, '__qualname__', handler)}. "
                f"Type-hint it with a ctx type (request: ctx.Request) or match a route parameter.")
    return kwargs


def _bindModel(modelClass: type, parameterName: str, value: Any) -> Any:
    found = modelClass.resolveRouteBinding(value)
    if found is None:
        raise ModelNotFound(modelClass.__name__, [value])
    return found


def _toResponse(result: Any) -> Response:
    if isinstance(result, Response):
        return result
    if hasattr(result, "toResponse"):
        return result.toResponse()
    if result is None:
        return Response(status_code=200)
    if isinstance(result, (dict, list)):
        return JSONResponse(result)
    if isinstance(result, bytes):
        return Response(result)
    if isinstance(result, tuple) and len(result) == 2:
        content, status = result
        return _toResponse(content) if not isinstance(content, (dict, list)) else JSONResponse(content, status_code=status)
    return HTMLResponse(str(result))

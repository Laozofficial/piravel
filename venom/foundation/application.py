"""The application: knows the project folder, loads its routes, and serves them.

    app = Application(basePath)
    asgi = app.asgi()        # hand this to uvicorn

Route files are ordinary Python executed once at boot. routes/web.py gets the `web`
middleware group (sessions, CSRF); routes/api.py is prefixed /api and gets the `api` group,
exactly as Laravel's RouteServiceProvider does. Every request runs through the middleware
pipeline: global middleware, the route's groups, the route's own middleware, the controller's.
"""

from __future__ import annotations

import contextvars

import importlib
import inspect
import os
import runpy
import sys
import traceback
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request as StarletteRequest
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount
from starlette.routing import Route as StarletteRoute
from starlette.staticfiles import StaticFiles


from venom.database import Database, connectionResolver
from venom.database.raw import configureRawDatabase
from venom.foundation.context import Context
from venom.http.cookies import CookieJar
from venom.http.exceptions import NotFound, RecordNotFoundException
from venom.http.method_spoofing import MethodSpoofing
from venom.http.middleware import MiddlewareRegistry, Pipeline
from venom.http.request import Request
from venom.routing.route import Route, RouteDefinition
from venom.support.config import config, loadDefaults, loadFromFolder
from venom.support.env import loadEnv
from venom.view import setViewPaths

_current: "Application | None" = None


class Application:
    def __init__(this, basePath: str | os.PathLike) -> None:
        global _current
        this.basePath = Path(basePath).resolve()
        this.booted = False
        this.middleware = MiddlewareRegistry()
        this.sessions: Any = None
        this._pipelines: dict[int, Pipeline] = {}
        this._registerDefaultMiddleware()
        _current = this

    @classmethod
    def current(cls) -> "Application":
        if _current is None:
            raise RuntimeError("No application has been created yet.")
        return _current

    def path(this, *parts: str) -> Path:
        return this.basePath.joinpath(*parts)

    def appPath(this, *parts: str) -> Path:
        return this.path("app", *parts)

    def setLocale(this, locale: str) -> None:
        from venom.translation import Lang

        Lang.setLocale(locale)

    def getLocale(this) -> str:
        from venom.translation import Lang

        return Lang.getLocale()

    def currentLocale(this) -> str:
        return this.getLocale()

    def isLocale(this, locale: str) -> bool:
        return this.getLocale() == locale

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

    # Boot ------------------------------------------------------------------------------------------

    def boot(this) -> "Application":
        global _current
        if this.booted:
            return this
        _current = this
        loadEnv(this.path(".env"))
        loadDefaults()
        loadFromFolder(this.configPath())
        if str(this.basePath) not in sys.path:
            sys.path.insert(0, str(this.basePath))
        this._forgetOtherProjects()
        this._configureLogging()
        this._configureEvents()
        this._configureCache()
        this._configureStorage()
        setViewPaths([this.resourcePath("views")], this.storagePath("framework", "views"))
        this._configureSessions()
        this._configureAuth()
        this._configureValidation()
        this._configureMail()
        this._configureQueue()
        this._configureNotifications()
        this._configureTranslation()
        Route.router.reset()
        Database.reset()
        configureRawDatabase(config("database"), this.basePath)
        this._pipelines = {}
        this.providers = this._loadProviders()
        for provider in this.providers:
            provider.register()
        this._loadRoutes()
        this._discoverListeners()
        for provider in this.providers:
            provider.boot()
        this.booted = True
        return this

    def _registerDefaultMiddleware(this) -> None:
        from venom.auth.middleware import ALIASES
        from venom.http.core_middleware import StartSession, VerifyCsrfToken

        this.middleware.group("web", [StartSession, VerifyCsrfToken])
        this.middleware.group("api", [])
        from venom.cache.limiter import ThrottleRequests

        this.middleware.alias(ALIASES)
        this.middleware.alias("csrf", VerifyCsrfToken)
        this.middleware.alias("throttle", ThrottleRequests)

    def _configureTranslation(this) -> None:
        from venom.translation import bootTranslation

        bootTranslation(this)

    def _configureEvents(this) -> None:
        from venom.events import bootEvents

        bootEvents(this)

    def _discoverListeners(this) -> None:
        from venom.events import discoverForApplication

        discoverForApplication(this)

    def _configureLogging(this) -> None:
        from venom.log import bootLogging

        bootLogging(this)

    def _configureCache(this) -> None:
        from venom.cache import bootCache
        from venom.cache.limiter import RateLimiter

        bootCache(this)
        RateLimiter.reset()

    def _configureStorage(this) -> None:
        from venom.storage import bootStorage

        bootStorage(this)

    def _configureSessions(this) -> None:
        from venom.session import SessionManager

        settings = config("session")
        this.sessions = SessionManager(settings if isinstance(settings, dict) else {}, str(config("app.name") or "venom"),
                                       this.basePath, str(config("app.key") or ""),
                                       connectionResolver("The database session driver"))

    def _configureAuth(this) -> None:
        from venom.auth import bootAuth

        bootAuth(this)

    def _configureValidation(this) -> None:
        from venom.validation import bootValidation

        bootValidation(this)

    def _configureQueue(this) -> None:
        from venom.queue import bootQueue

        bootQueue(this)

    def _configureNotifications(this) -> None:
        from venom.notifications import bootNotifications

        bootNotifications(this)

    def _configureMail(this) -> None:
        from venom.mail import bootMail

        bootMail(this)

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
        _controllerInstances.clear()

    def _loadProviders(this) -> list:
        """The providers installed packages offer first (package discovery), then the ones
        bootstrap/providers.py lists, in load order. A package offers one through the
        `venom.providers` entry point; `dontDiscover = ['venomorm']` (or ['*']) in
        bootstrap/providers.py turns discovered ones off, as Laravel's dont-discover does."""
        listing = this.path("bootstrap", "providers.py")
        namespace = runpy.run_path(str(listing), run_name="bootstrap.providers") if listing.is_file() else {}
        listed = list(namespace.get("providers", []))
        providers = [providerClass(this) for providerClass in
                     discoverProviders(namespace.get("dontDiscover", []), listed)]
        for dotted in listed:
            providers.append(_importProvider(dotted)(this))
        return providers

    def _loadRoutes(this) -> None:
        web = this.routesPath("web.py")
        api = this.routesPath("api.py")
        if web.is_file():
            with Route.middleware("web").group():
                runpy.run_path(str(web), run_name="routes.web")
        if api.is_file():
            with Route.prefix("api").middleware("api").group():
                runpy.run_path(str(api), run_name="routes.api")
        this._loadChannelRoutes()
        this._loadConsoleRoutes()

    def _loadChannelRoutes(this) -> None:
        """routes/channels.py: who may listen on each broadcast channel, and POST /broadcasting/auth."""
        channels = this.routesPath("channels.py")
        if not channels.is_file():
            return
        from venom.broadcasting import manager as broadcaster

        broadcaster.registry.reset()
        runpy.run_path(str(channels), run_name="routes.channels")

        def authorizeChannel(request: Request):
            return broadcaster.auth(request)

        with Route.middleware("web").group():
            Route.match(["GET", "POST"], "/broadcasting/auth", authorizeChannel).name("broadcasting.auth")

    def _loadConsoleRoutes(this) -> None:
        """routes/console.py: Artisan closure commands and the Schedule."""
        from venom.console.artisan import Artisan
        from venom.console.scheduling import bootSchedule

        Artisan.reset()
        bootSchedule(this)
        console = this.routesPath("console.py")
        if console.is_file():
            runpy.run_path(str(console), run_name="routes.console")

    # Serving -----------------------------------------------------------------------------------------

    def asgi(this) -> Starlette:
        this.boot()
        from venom.routing.route import expandUri

        # A route with optional parameters ({name?}) answers each of its shorter paths too.
        routes = [
            StarletteRoute(path, this._endpoint(route), methods=route.methods,
                           name=route.routeName if index == 0 else None)
            for route in Route.router.routes
            for index, path in enumerate(expandUri(route.uri))
        ]
        # A local disk with `serve` on is served at its url, so storage:link is not needed in development
        from venom.storage import Storage

        for urlPath, disk in Storage.manager.servedDisks():
            if urlPath != "/":
                routes.append(Mount(urlPath, StaticFiles(directory=disk.path(), check_dir=False), name=f"disk.{disk.name}"))
        # Files in public/ are served as they are, the way a web server would in front of Laravel.
        if this.publicPath().is_dir():
            routes.append(Mount("/", StaticFiles(directory=str(this.publicPath()), check_dir=False), name="public"))
        if Route.router.fallbackAction is not None:
            fallback = RouteDefinition(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"], "/{path:path}",
                                       Route.router.fallbackAction, middlewares=["web"])
            routes.append(StarletteRoute(fallback.uri, this._endpoint(fallback), methods=fallback.methods))
        # Starlette's own debug page is off: Venom renders its teaching page from _serverError instead.
        # Forms post _method=PUT/PATCH/DELETE; MethodSpoofing routes them by that method, before routing.
        return Starlette(debug=False, routes=routes, middleware=[Middleware(MethodSpoofing)],
                         exception_handlers={404: this._notFound, 405: this._notFound,
                                             Exception: this._serverError})

    def wsgi(this):
        """The same app for WSGI servers: Apache mod_wsgi, Passenger (cPanel's "Setup Python App"),
        gunicorn's sync workers, or plain CGI through public/index.cgi."""
        from venom.foundation.wsgi import WsgiAdapter

        return WsgiAdapter(this.asgi())

    def _endpoint(this, route: RouteDefinition):
        async def endpoint(incoming: StarletteRequest) -> Response:
            body = await incoming.body()
            if "api" in route.middlewares:
                # Routes from routes/api.py speak JSON: errors, validation and auth failures included.
                incoming.scope["venom.api"] = True
            request = Request(incoming.scope, body, incoming.path_params)
            cookies = CookieJar(request, this._cookieDefaults())
            with Context(request) as requestContext:
                requestContext.set("route", route)
                requestContext.set("cookies", cookies)
                this._bindAuth(request, cookies, requestContext)
                try:
                    # The worker thread must see this request's Context, so it runs inside a copy of ours.
                    result = await run_in_threadpool(contextvars.copy_context().run, this._handle, route, request)
                    response = _toResponse(result)
                except Exception as error:
                    if NotFound.matches(error):
                        response = await this._notFound(incoming, error)
                    else:
                        rendered = this._renderException(request, error)
                        if rendered is None:
                            this._reportException(error, incoming)
                            raise
                        response = rendered
                cookies.applyTo(response)
            return response

        return endpoint

    def _cookieDefaults(this) -> dict[str, Any]:
        sessions = this.sessions
        if sessions is None:
            return {}
        return {"path": sessions.path, "domain": sessions.domain, "secure": sessions.secure, "sameSite": sessions.sameSite}

    def _bindAuth(this, request: Request, cookies: CookieJar, requestContext: Context) -> None:
        from venom_auth.manager import RequestAuth, manager

        requestContext.set("auth", RequestAuth(manager, request, None, cookies))

    def _handle(this, route: RouteDefinition, request: Request) -> Any:
        """Inside the thread pool: middleware, then the action."""
        return this._pipeline(route).run(request)

    def _pipeline(this, route: RouteDefinition) -> Pipeline:
        key = id(route)
        if key not in this._pipelines:
            handler, controller = _resolveAction(route.action)
            names = list(this.middleware.globalMiddleware) + list(route.middlewares)
            names += list(getattr(controller, "middleware", []) or [])
            resolved = this.middleware.resolve(names)
            if route.excludedMiddlewares:
                excluded = {item for item, _parameters in this.middleware.resolve(route.excludedMiddlewares)}
                resolved = [(item, parameters) for item, parameters in resolved if item not in excluded]
            this._pipelines[key] = Pipeline(resolved, lambda request, route=route: this._respond(route, request))
        return this._pipelines[key]

    def _respond(this, route: RouteDefinition, request: Request) -> Any:
        """The action's result becomes a response before the middleware unwinds, as Laravel's router does:
        a view still sees the flash data StartSession ages away when it saves, and a validation or
        authorization failure is already a redirect or a 422 when StartSession saves the errors it flashed."""
        try:
            return _toResponse(this._invoke(route, request))
        except Exception as error:
            if NotFound.matches(error):
                raise
            rendered = this._renderException(request, error)
            if rendered is None:
                raise
            return rendered

    def _invoke(this, route: RouteDefinition, request: Request) -> Any:
        from venom.foundation.context import context

        handler, _controller = _resolveAction(route.action)
        kwargs = _injectArguments(handler, request, context())
        return handler(**kwargs)

    def _reportException(this, error: Exception, incoming: StarletteRequest | None = None) -> None:
        """Every unhandled exception reaches the log, as Laravel's handler reports them."""
        from venom.log import Log

        try:
            context: dict[str, Any] = {"exception": error}
            if incoming is not None:
                context["url"] = str(incoming.url)
                context["method"] = incoming.method
            Log.error(f"{type(error).__name__}: {error}", context)
        except Exception:  # noqa: BLE001  (a broken log channel must not hide the real error)
            pass

    def _renderException(this, request: Request, error: Exception) -> Response | None:
        from venom.auth.errors import renderException

        return renderException(request, error)

    async def _notFound(this, incoming: StarletteRequest, error: Exception) -> Response:
        status = getattr(error, "status_code", 404)
        message = "Not Found" if status == 404 else "Method Not Allowed"
        if NotFound.matches(error) and config("app.debug"):
            message = str(error)
        if _wantsJson(incoming):
            return JSONResponse({"message": message}, status_code=status)
        return HTMLResponse(f"<h1>{status} {message}</h1>", status_code=status)

    async def _serverError(this, incoming: StarletteRequest, error: Exception) -> Response:
        """With APP_DEBUG on, the page that explains the error and how to fix it; otherwise a plain 500."""
        wantsJson = _wantsJson(incoming)
        if config("app.debug"):
            from venom.foundation.errors import errorPayload, renderErrorPage

            try:
                if wantsJson:
                    return JSONResponse(errorPayload(error, incoming), status_code=500)
                return HTMLResponse(renderErrorPage(error, incoming), status_code=500)
            except Exception:  # noqa: BLE001  (if the error page itself fails, the plain traceback still helps)
                text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
                return PlainTextResponse(text, status_code=500)
        if wantsJson:
            return JSONResponse({"message": "Server Error"}, status_code=500)
        return HTMLResponse("<h1>500 Server Error</h1>", status_code=500)


def _wantsJson(incoming: StarletteRequest) -> bool:
    """JSON for API clients: a request under /api (or to an api route), or one that asks for JSON."""
    path = incoming.url.path
    return (bool(incoming.scope.get("venom.api")) or path == "/api" or path.startswith("/api/")
            or "application/json" in incoming.headers.get("accept", "")
            or "application/json" in incoming.headers.get("content-type", ""))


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


_controllerInstances: dict[Any, Any] = {}


def _resolveAction(action: Any) -> tuple[Any, Any]:
    if action is None:
        raise TypeError("This route has no action. Pass one, Route.get('/', handler), "
                        "or put @Route.get('/') directly above a function.")
    if isinstance(action, str) and "@" in action:
        # 'app.Http.Controllers.Auth.LoginController@login', Laravel's string form
        dotted, method = action.rsplit("@", 1)
        action = [_importProvider(dotted), method]
    if isinstance(action, (list, tuple)) and len(action) == 2:
        controller, method = action
        if isinstance(controller, type):
            instance = _controllerInstances.get(controller)
            if instance is None:
                instance = _controllerInstances[controller] = controller()
        else:
            instance = controller
        handler = getattr(instance, method, None)
        if handler is None:
            raise AttributeError(
                f"{type(instance).__name__} has no action named \"{method}\". "
                f"Add `def {method}(this, ...):` to the controller or fix the route.")
        return handler, instance
    if isinstance(action, type) and "__call__" in vars(action):
        # A single-action controller, like Laravel's __invoke: Route.get('/about', AboutController)
        instance = _controllerInstances.get(action)
        if instance is None:
            instance = _controllerInstances[action] = action()
        return instance.__call__, instance
    if callable(action):
        return action, None
    raise TypeError(f"Route action must be a callable, [Controller, 'method'] or 'module.Controller@method', got {action!r}.")


def discoverProviders(dontDiscover: list[str] | tuple[str, ...] = (), alreadyListed: list[str] = ()) -> list[type]:
    """The service providers installed packages register under the `venom.providers` entry
    point: venomorm offers venomorm.venom:DatabaseServiceProvider. A name in dontDiscover (the
    entry point's name, its distribution, or '*') skips it; one the app lists itself loads once."""
    from importlib.metadata import entry_points

    skipped = set(dontDiscover)
    if "*" in skipped:
        return []
    found = []
    for entryPoint in sorted(entry_points(group="venom.providers"), key=lambda point: point.name):
        distribution = getattr(getattr(entryPoint, "dist", None), "name", None)
        dotted = entryPoint.value.replace(":", ".")
        if entryPoint.name in skipped or distribution in skipped or dotted in skipped or dotted in alreadyListed:
            continue
        found.append(entryPoint.load())
    return found


def _injectArguments(handler: Any, request: Request, context: Context) -> dict[str, Any]:
    from venom import ctx

    kwargs: dict[str, Any] = {}
    try:
        signature = inspect.signature(handler)
    except (TypeError, ValueError):
        return kwargs
    for name, param in signature.parameters.items():
        if name == "this":
            continue
        annotation = param.annotation
        if isinstance(annotation, type) and annotation is not Request and issubclass(annotation, Request):
            # A FormRequest: built from the request and validated before the action is entered
            formRequest = annotation.createFrom(request) if hasattr(annotation, "createFrom") else annotation(
                request.scope, request.body, request.routeParams)
            if hasattr(formRequest, "validateResolved"):
                formRequest.validateResolved()
            kwargs[name] = formRequest
        elif annotation is Request or annotation is ctx.Request or name == "request":
            kwargs[name] = request
        elif annotation is Context or annotation is ctx.Context or name in ("context", "c"):
            kwargs[name] = context
        elif name in request.routeParams and isinstance(annotation, type) and callable(
                getattr(annotation, "resolveRouteBinding", None)):
            # Route model binding: `def show(this, post: Post)` for /posts/{post} loads the Post or 404s.
            # Any class with resolveRouteBinding(value, field=None) works, whichever ORM it comes from.
            kwargs[name] = _bindModel(annotation, name, request.routeParams[name])
            bound = context.get("boundModels")
            if bound is None:
                bound = {}
                context.set("boundModels", bound)
            bound[name] = kwargs[name]
        elif name in request.routeParams:
            kwargs[name] = request.routeParams[name]
        elif name in _optionalParameters(context):
            # An optional route parameter that was left off: the action's default, or None.
            kwargs[name] = None if param.default is inspect.Parameter.empty else param.default
        elif isinstance(annotation, type) and issubclass(annotation, ctx._Injectable) and annotation.resolvable():
            kwargs[name] = annotation.resolve(context)
        elif param.default is not inspect.Parameter.empty:
            continue
        else:
            raise TypeError(
                f"Cannot resolve parameter \"{name}\" for {getattr(handler, '__qualname__', handler)}. "
                f"Type-hint it with a ctx type (request: ctx.Request) or match a route parameter.")
    return kwargs


def _optionalParameters(context: Context) -> list[str]:
    from venom.routing.route import optionalParameters

    route = context.get("route")
    return optionalParameters(route.uri) if route is not None else []


def _bindModel(modelClass: type, parameterName: str, value: Any) -> Any:
    found = modelClass.resolveRouteBinding(value)
    if found is None:
        raise RecordNotFoundException(modelClass.__name__, value)
    return found


def _toResponse(result: Any) -> Response:
    if isinstance(result, Response):
        return result
    if hasattr(result, "toResponse"):
        return result.toResponse()
    if result is None:
        return Response(status_code=200)
    if isinstance(result, (dict, list)):
        from venom.http.resources import VenomJsonResponse

        return VenomJsonResponse(result)
    if hasattr(result, "toArray") or hasattr(result, "toDict"):
        from venom.http.resources import VenomJsonResponse

        return VenomJsonResponse(result, status_code=201 if getattr(result, "wasRecentlyCreated", False) else 200)
    if isinstance(result, bytes):
        return Response(result)
    if isinstance(result, tuple) and len(result) == 2:
        content, status = result
        response = _toResponse(content)
        response.status_code = int(status)
        return response
    return HTMLResponse(str(result))

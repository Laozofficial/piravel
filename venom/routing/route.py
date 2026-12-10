"""The Route facade: Laravel's routing API on a module-level router.

    Route.get('/posts', [PostController, 'index']).name('posts.index')
    Route.apiResource('posts', PostController).only(['index', 'show'])

    with Route.middleware('auth').prefix('admin').group():
        Route.get('/dashboard', [AdminController, 'index'])

A closure route with more than one expression is a decorated function, because a
Python lambda cannot hold statements:

    @Route.get('/')
    def welcome():
        return view('welcome')

Groups are `with` blocks for the same reason. Those two are the only structural
differences from a Laravel routes file.
"""

from __future__ import annotations

import fnmatch
import re

from dataclasses import dataclass, field
from typing import Any, Callable

Action = Callable[..., Any] | list | tuple | str

_RESOURCE_ACTIONS: list[tuple[str, list[str], str, str]] = [
    # action, methods, uri suffix, name
    ("index", ["GET"], "", "index"),
    ("create", ["GET"], "/create", "create"),
    ("store", ["POST"], "", "store"),
    ("show", ["GET"], "/{param}", "show"),
    ("edit", ["GET"], "/{param}/edit", "edit"),
    ("update", ["PUT", "PATCH"], "/{param}", "update"),
    ("destroy", ["DELETE"], "/{param}", "destroy"),
]
_API_ACTIONS = ["index", "store", "show", "update", "destroy"]
# The actions a shallow nested resource serves without its parent in the URI
_SHALLOW_ACTIONS = {"show", "edit", "update", "destroy"}

# Starlette's own parameter types; any other word after the colon is a binding field: {post:slug}
PARAMETER_TYPES = {"str", "int", "float", "path", "uuid"}

_ALPHA = "[a-zA-Z]+"
_ALPHA_NUMERIC = "[a-zA-Z0-9]+"
_NUMBER = "[0-9]+"
_UUID = "[\\da-fA-F]{8}-[\\da-fA-F]{4}-[\\da-fA-F]{4}-[\\da-fA-F]{4}-[\\da-fA-F]{12}"
_ULID = "[0-7][0-9a-hjkmnp-tv-zA-HJKMNP-TV-Z]{25}"


class _ConstraintMethods:
    """where() and its shortcuts, shared by routes and groups. Each adds a regex a parameter must match."""

    wheres: dict[str, str]

    def where(this, name: str | dict[str, str], expression: str | None = None) -> Any:
        constraints = name if isinstance(name, dict) else {name: expression}
        for parameter, pattern in constraints.items():
            this.wheres[parameter] = str(pattern)
        return this

    def _whereEach(this, names: tuple[Any, ...], expression: str) -> Any:
        flat: list[str] = []
        for name in names:
            flat.extend(name if isinstance(name, (list, tuple)) else [name])
        return this.where({name: expression for name in flat})

    def whereNumber(this, *names: Any) -> Any:
        return this._whereEach(names, _NUMBER)

    def whereAlpha(this, *names: Any) -> Any:
        return this._whereEach(names, _ALPHA)

    def whereAlphaNumeric(this, *names: Any) -> Any:
        return this._whereEach(names, _ALPHA_NUMERIC)

    def whereUuid(this, *names: Any) -> Any:
        return this._whereEach(names, _UUID)

    def whereUlid(this, *names: Any) -> Any:
        return this._whereEach(names, _ULID)

    def whereIn(this, name: str | list[str], values: list[Any]) -> Any:
        """The parameter must be one of the values: whereIn('category', ['movie', 'song'])."""
        expression = "|".join(re.escape(str(value)) for value in values)
        return this._whereEach((name,), f"(?:{expression})")


@dataclass
class RouteDefinition(_ConstraintMethods):
    methods: list[str]
    uri: str
    action: Any
    middlewares: list[str] = field(default_factory=list)
    routeName: str | None = None
    namePrefix: str = ""
    excludedMiddlewares: list[str] = field(default_factory=list)
    wheres: dict[str, str] = field(default_factory=dict)
    domainPattern: str | None = None
    scopeBindingsFlag: bool | None = None
    missingCallback: Callable[..., Any] | None = None
    withTrashedFlag: bool = False
    defaultValues: dict[str, Any] = field(default_factory=dict)
    # Framework routes (the health check, broadcasting auth) are rebuilt at boot, never cached.
    isInternal: bool = False

    def name(this, name: str) -> "RouteDefinition":
        this.routeName = this.namePrefix + name
        return this

    def middleware(this, *names: str) -> "RouteDefinition":
        this.middlewares.extend(names)
        return this

    def __call__(this, function: Callable[..., Any]) -> Callable[..., Any]:
        """`@Route.get('/')` above a function makes that function the route's action."""
        this.action = function
        return function

    def withoutMiddleware(this, *names: str) -> "RouteDefinition":
        """Skip middleware a group would otherwise add, like Laravel: `.withoutMiddleware('csrf')`."""
        this.middlewares = [existing for existing in this.middlewares if existing not in names]
        this.excludedMiddlewares.extend(names)
        return this

    def domain(this, pattern: str) -> "RouteDefinition":
        """Only answer requests for this host; '{account}.example.com' passes `account` to the action."""
        this.domainPattern = pattern
        return this

    def scopeBindings(this) -> "RouteDefinition":
        """A nested model must belong to the one before it: /users/{user}/posts/{post}."""
        this.scopeBindingsFlag = True
        return this

    def withoutScopedBindings(this) -> "RouteDefinition":
        this.scopeBindingsFlag = False
        return this

    def missing(this, callback: Callable[..., Any]) -> "RouteDefinition":
        """What to return when a bound model is not found, instead of a 404."""
        this.missingCallback = callback
        return this

    def withTrashed(this, enabled: bool = True) -> "RouteDefinition":
        """Let route model binding find soft-deleted models too."""
        this.withTrashedFlag = enabled
        return this

    def defaults(this, name: str, value: Any) -> "RouteDefinition":
        """A value for a parameter the caller leaves out when generating the URL."""
        this.defaultValues[name] = value
        return this

    @property
    def bindingFields(this) -> dict[str, str]:
        """The custom binding keys in the URI: {post:slug} gives {'post': 'slug'}."""
        return {match.group(1): match.group(2) for match in PARAMETER.finditer(this.uri)
                if match.group(2) and match.group(2) not in PARAMETER_TYPES}

    def parameterNames(this) -> list[str]:
        return domainParameterNames(this.domainPattern) + parameterNames(this.uri)

    def actionName(this) -> str | None:
        """'module.Controller@method' for a controller action, None for a closure, as Laravel reports it."""
        action = this.action
        if isinstance(action, str):
            return action
        if isinstance(action, (list, tuple)) and len(action) == 2:
            controller, method = action
            controllerClass = controller if isinstance(controller, type) else type(controller)
            return f"{controllerClass.__module__}.{controllerClass.__qualname__}@{method}"
        if isinstance(action, type):
            return f"{action.__module__}.{action.__qualname__}"
        return None


class RouteGroup(_ConstraintMethods):
    """Pending group attributes. Enter it with `with ... .group():`."""

    def __init__(this, router: "Router", prefix: str = "", middlewares: list[str] | None = None,
                 namePrefix: str = ""):
        this.router = router
        this._prefix = prefix
        this._middlewares = list(middlewares or [])
        this._namePrefix = namePrefix
        this._excludedMiddlewares: list[str] = []
        this.wheres: dict[str, str] = {}
        this._domain: str | None = None
        this._controller: Any = None
        this._scopeBindings: bool | None = None
        this._withTrashed = False
        this._missing: Callable[..., Any] | None = None

    def prefix(this, prefix: str) -> "RouteGroup":
        this._prefix = _joinPrefix(this._prefix, prefix)
        return this

    def middleware(this, *names: str) -> "RouteGroup":
        this._middlewares.extend(names)
        return this

    def withoutMiddleware(this, *names: str) -> "RouteGroup":
        this._excludedMiddlewares.extend(names)
        return this

    def name(this, prefix: str) -> "RouteGroup":
        this._namePrefix += prefix
        return this

    def domain(this, pattern: str) -> "RouteGroup":
        this._domain = pattern
        return this

    def controller(this, controller: Any) -> "RouteGroup":
        """Routes inside may name just the method: Route.get('/orders/{id}', 'show')."""
        this._controller = controller
        return this

    def scopeBindings(this) -> "RouteGroup":
        this._scopeBindings = True
        return this

    def withoutScopedBindings(this) -> "RouteGroup":
        this._scopeBindings = False
        return this

    def withTrashed(this, enabled: bool = True) -> "RouteGroup":
        this._withTrashed = enabled
        return this

    def missing(this, callback: Callable[..., Any]) -> "RouteGroup":
        this._missing = callback
        return this

    def group(this, callback: Callable[[], Any] | None = None) -> "RouteGroup":
        """`with ....group():` or, as in Laravel, `.group(lambda: ...)` / `.group(registerRoutes)`."""
        if callback is not None:
            with this:
                callback()
        return this

    def __enter__(this) -> "RouteGroup":
        this.router._stack.append(this)
        return this

    def __exit__(this, *_exceptionInfo: object) -> None:
        this.router._stack.pop()


class _RegistrationOptions:
    """Options a resource or singleton keeps, so they survive only()/exclude() re-registering."""

    def _initOptions(this) -> None:
        this._middlewares: list[str] = []
        this._excludedMiddlewares: list[str] = []
        this._wheres: dict[str, str] = {}
        this._missing: Callable[..., Any] | None = None
        this._withTrashed: list[str] | bool = False
        this._names: dict[str, str] = {}
        this._registered: list[RouteDefinition] = []

    def _applyOptions(this, route: RouteDefinition, action: str) -> None:
        if this._middlewares:
            route.middleware(*this._middlewares)
        if this._excludedMiddlewares:
            route.withoutMiddleware(*this._excludedMiddlewares)
        if this._wheres:
            route.where(dict(this._wheres))
        if this._missing is not None:
            route.missing(this._missing)
        if this._withTrashed is True or (isinstance(this._withTrashed, list) and action in this._withTrashed):
            route.withTrashed()
        if action in this._names:
            route.routeName = this._names[action]

    def middleware(this, *names: str) -> Any:
        this._middlewares.extend(names)
        for route in this._registered:
            route.middleware(*names)
        return this

    def withoutMiddleware(this, *names: str) -> Any:
        this._excludedMiddlewares.extend(names)
        for route in this._registered:
            route.withoutMiddleware(*names)
        return this

    def where(this, name: str | dict[str, str], expression: str | None = None) -> Any:
        this._wheres.update(name if isinstance(name, dict) else {name: str(expression)})
        return this._reregister()

    def missing(this, callback: Callable[..., Any]) -> Any:
        this._missing = callback
        return this._reregister()

    def withTrashed(this, actions: list[str] | None = None) -> Any:
        """Soft-deleted models bind too: every action, or only the ones named (Laravel's withTrashed(['show']))."""
        this._withTrashed = list(actions) if actions else True
        return this._reregister()

    def names(this, names: dict[str, str]) -> Any:
        this._names.update(names)
        for route in this._registered:
            action = route.routeName.rsplit(".", 1)[-1] if route.routeName else ""
            if action in names:
                route.routeName = names[action]
        return this

    def _reregister(this) -> Any:
        this._register()
        return this

    def _register(this) -> None:
        raise NotImplementedError


class ResourceRegistration(_RegistrationOptions):
    def __init__(this, router: "Router", name: str, controller: Any, actions: list[str],
                 shallowAllowed: bool = True):
        this.router = router
        this.resourceName = name
        this.controller = controller
        this._actions = list(actions)
        this._shallow = False
        this._scoped: dict[str, str] | None = None
        this._initOptions()
        # Captured now, so a later only() re-registers inside the same group, not outside it.
        this._groupStack = list(router._stack)
        this._register()

    def _register(this) -> None:
        for route in this._registered:
            if route in this.router.routes:
                this.router.routes.remove(route)
        this._registered = []
        segments = this.resourceName.split(".")
        base = ""
        for segment in segments[:-1]:
            parent = _singular(segment)
            key = (this._scoped or {}).get(parent)
            base += f"/{segment}/{{{parent}{':' + key if key else ''}}}"
        last = segments[-1]
        param = _singular(last)
        childKey = (this._scoped or {}).get(param)
        placeholder = "{" + param + (f":{childKey}" if childKey else "") + "}"
        nested = len(segments) > 1
        savedStack = this.router._stack
        this.router._stack = this._groupStack
        try:
            for action, methods, suffix, name in _RESOURCE_ACTIONS:
                if action not in this._actions:
                    continue
                prefix = "" if (this._shallow and nested and action in _SHALLOW_ACTIONS) else base
                uri = f"{prefix}/{last}{suffix.replace('{param}', placeholder)}"
                route = this.router.add(methods, uri, [this.controller, action])
                route.name(f"{this.resourceName}.{name}")
                if this._scoped is not None and nested:
                    route.scopeBindings()
                this._applyOptions(route, action)
                this._registered.append(route)
        finally:
            this.router._stack = savedStack

    def only(this, actions: list[str]) -> "ResourceRegistration":
        this._actions = [action for action in this._actions if action in actions]
        this._register()
        return this

    def exclude(this, actions: list[str]) -> "ResourceRegistration":
        """Laravel's except(); `except` is a Python keyword."""
        this._actions = [action for action in this._actions if action not in actions]
        this._register()
        return this

    def shallow(this) -> "ResourceRegistration":
        """Nested, but show/edit/update/destroy drop the parent: /comments/{comment}."""
        this._shallow = True
        return this._reregister()

    def scoped(this, fields: dict[str, str] | None = None) -> "ResourceRegistration":
        """A nested child must belong to its parent, optionally bound by another column:
        Route.resource('photos.comments', C).scoped({'comment': 'slug'})."""
        this._scoped = dict(fields or {})
        return this._reregister()


_SINGLETON_ACTIONS: list[tuple[str, list[str], str]] = [
    ("create", ["GET"], "/create"),
    ("store", ["POST"], ""),
    ("show", ["GET", "HEAD"], ""),
    ("edit", ["GET", "HEAD"], "/edit"),
    ("update", ["PUT", "PATCH"], ""),
    ("destroy", ["DELETE"], ""),
]


class SingletonRegistration(_RegistrationOptions):
    """A resource there is only one of: a user's profile, a photo's thumbnail. No index, no ids."""

    def __init__(this, router: "Router", name: str, controller: Any, api: bool = False) -> None:
        this.router = router
        this.resourceName = name
        this.controller = controller
        this.api = api
        this._creatable = False
        this._destroyable = False
        this._only: list[str] | None = None
        this._except: list[str] = []
        this._initOptions()
        this._groupStack = list(router._stack)
        this._register()

    def _actionList(this) -> list[str]:
        actions = ["show", "update"] if this.api else ["show", "edit", "update"]
        if this._creatable:
            actions = (["store"] if this.api else ["create", "store"]) + actions + ["destroy"]
        elif this._destroyable:
            actions = actions + ["destroy"]
        if this._only is not None:
            actions = [action for action in actions if action in this._only]
        return [action for action in actions if action not in this._except]

    def _register(this) -> None:
        for route in this._registered:
            if route in this.router.routes:
                this.router.routes.remove(route)
        this._registered = []
        segments = this.resourceName.split(".")
        base = "".join(f"/{segment}/{{{_singular(segment)}}}" for segment in segments[:-1])
        actions = this._actionList()
        savedStack = this.router._stack
        this.router._stack = this._groupStack
        try:
            for action, methods, suffix in _SINGLETON_ACTIONS:
                if action not in actions:
                    continue
                route = this.router.add(methods, f"{base}/{segments[-1]}{suffix}", [this.controller, action])
                route.name(f"{this.resourceName}.{action}")
                this._applyOptions(route, action)
                this._registered.append(route)
        finally:
            this.router._stack = savedStack

    def creatable(this) -> "SingletonRegistration":
        """Add create, store and destroy: the singleton may not exist yet."""
        this._creatable = True
        return this._reregister()

    def destroyable(this) -> "SingletonRegistration":
        this._destroyable = True
        return this._reregister()

    def only(this, actions: list[str]) -> "SingletonRegistration":
        this._only = list(actions)
        return this._reregister()

    def exclude(this, actions: list[str]) -> "SingletonRegistration":
        this._except = list(actions)
        return this._reregister()


class Router:
    def __init__(this) -> None:
        this.routes: list[RouteDefinition] = []
        this.fallbackAction: Any = None
        this._stack: list[RouteGroup] = []
        # Route.pattern: constraints every route with that parameter gets
        this.patterns: dict[str, str] = {}
        # Route.bind and Route.model: explicit bindings by parameter name
        this.binders: dict[str, Callable[..., Any]] = {}
        this.models: dict[str, tuple[type, Callable[..., Any] | None]] = {}
        # URL.defaults: values filled into any route that has the parameter
        this.defaultParameters: dict[str, Any] = {}

    def reset(this) -> None:
        this.__init__()

    def _attributes(this) -> tuple[str, list[str], str]:
        prefix, middlewares, namePrefix = "", [], ""
        for group in this._stack:
            prefix = _joinPrefix(prefix, group._prefix)
            middlewares += group._middlewares
            namePrefix += group._namePrefix
        return prefix, middlewares, namePrefix

    def add(this, methods: list[str], uri: str, action: Any) -> RouteDefinition:
        prefix, middlewares, namePrefix = this._attributes()
        full = _joinPrefix(prefix, uri) or "/"
        controller = next((group._controller for group in reversed(this._stack) if group._controller is not None), None)
        if controller is not None and isinstance(action, str) and "@" not in action:
            action = [controller, action]
        route = RouteDefinition(methods=[method.upper() for method in methods], uri=full, action=action,
                                middlewares=list(middlewares), namePrefix=namePrefix)
        for group in this._stack:
            route.wheres.update(group.wheres)
            if group._domain is not None:
                route.domainPattern = group._domain
            if group._scopeBindings is not None:
                route.scopeBindingsFlag = group._scopeBindings
            if group._withTrashed:
                route.withTrashedFlag = True
            if group._missing is not None:
                route.missingCallback = group._missing
            if group._excludedMiddlewares:
                route.withoutMiddleware(*group._excludedMiddlewares)
        this.routes.append(route)
        return route

    def group(this, **attributes: Any) -> RouteGroup:
        group = RouteGroup(this, attributes.get("prefix", ""), _listOf(attributes.get("middleware")),
                           attributes.get("name", attributes.get("as", "")))
        if attributes.get("domain"):
            group.domain(attributes["domain"])
        if attributes.get("where"):
            group.where(attributes["where"])
        if attributes.get("controller") is not None:
            group.controller(attributes["controller"])
        if attributes.get("withoutMiddleware"):
            group.withoutMiddleware(*_listOf(attributes["withoutMiddleware"]))
        return group

    def byName(this, name: str) -> RouteDefinition | None:
        return next((route for route in this.routes if route.routeName == name), None)

    def url(this, name: str, params: dict[str, Any] | None = None) -> str:
        route = this.byName(name)
        if route is None:
            raise LookupError(f"Route [{name}] not defined.")
        values = dict(params or {})
        for parameter in route.parameterNames():
            if parameter not in values:
                if parameter in route.defaultValues:
                    values[parameter] = route.defaultValues[parameter]
                elif parameter in this.defaultParameters:
                    values[parameter] = this.defaultParameters[parameter]
        path = fillUri(route.uri, values, route.bindingFields, domainParameterNames(route.domainPattern))
        if route.domainPattern:
            from venom.support.config import config

            host = fillDomain(route.domainPattern, values)
            scheme = str(config("app.url") or "http://").split("://", 1)[0] or "http"
            return f"{scheme}://{host}{path}"
        return path

    def constraintsFor(this, route: RouteDefinition) -> dict[str, str]:
        """The regex each parameter must match: global patterns, then the route's own."""
        names = set(route.parameterNames())
        constraints = {name: pattern for name, pattern in this.patterns.items() if name in names}
        constraints.update(route.wheres)
        return constraints


class Route:
    """The facade. Every method registers on the module-level router."""

    router = Router()

    @classmethod
    def get(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["GET", "HEAD"], uri, action)

    @classmethod
    def post(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["POST"], uri, action)

    @classmethod
    def put(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["PUT"], uri, action)

    @classmethod
    def patch(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["PATCH"], uri, action)

    @classmethod
    def delete(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["DELETE"], uri, action)

    @classmethod
    def options(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["OPTIONS"], uri, action)

    @classmethod
    def any(cls, uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], uri, action)

    @classmethod
    def match(cls, methods: list[str], uri: str, action: Action | None = None) -> RouteDefinition:
        return cls.router.add(methods, uri, action)

    @classmethod
    def redirect(cls, fromUri: str, toUri: str, status: int = 302) -> RouteDefinition:
        """Kept closure-free (a RedirectAction) so a routes file using it can still be cached."""
        return cls.router.add(["GET", "HEAD"], fromUri, RedirectAction(toUri, status))

    @classmethod
    def permanentRedirect(cls, fromUri: str, toUri: str) -> RouteDefinition:
        return cls.redirect(fromUri, toUri, 301)

    @classmethod
    def view(cls, uri: str, name: str, data: dict | None = None, status: int = 200) -> RouteDefinition:
        return cls.router.add(["GET", "HEAD"], uri, ViewAction(name, data or {}, status))

    @classmethod
    def resource(cls, name: str, controller: Any) -> ResourceRegistration:
        return ResourceRegistration(cls.router, name, controller, [action for action, *_rest in _RESOURCE_ACTIONS])

    @classmethod
    def apiResource(cls, name: str, controller: Any) -> ResourceRegistration:
        return ResourceRegistration(cls.router, name, controller, _API_ACTIONS)

    @classmethod
    def resources(cls, resources: dict[str, Any]) -> list[ResourceRegistration]:
        return [cls.resource(name, controller) for name, controller in resources.items()]

    @classmethod
    def apiResources(cls, resources: dict[str, Any]) -> list[ResourceRegistration]:
        return [cls.apiResource(name, controller) for name, controller in resources.items()]

    @classmethod
    def singleton(cls, name: str, controller: Any) -> SingletonRegistration:
        """Route.singleton('profile', ProfileController): show, edit and update at /profile."""
        return SingletonRegistration(cls.router, name, controller)

    @classmethod
    def apiSingleton(cls, name: str, controller: Any) -> SingletonRegistration:
        return SingletonRegistration(cls.router, name, controller, api=True)

    @classmethod
    def fallback(cls, action: Action) -> Action:
        """The route for URLs nothing else matched. Works as a decorator too: @Route.fallback"""
        cls.router.fallbackAction = action
        return action

    @classmethod
    def prefix(cls, prefix: str) -> RouteGroup:
        return RouteGroup(cls.router).prefix(prefix)

    @classmethod
    def middleware(cls, *names: str) -> RouteGroup:
        return RouteGroup(cls.router).middleware(*names)

    @classmethod
    def withoutMiddleware(cls, *names: str) -> RouteGroup:
        return RouteGroup(cls.router).withoutMiddleware(*names)

    @classmethod
    def name(cls, prefix: str) -> RouteGroup:
        return RouteGroup(cls.router).name(prefix)

    @classmethod
    def domain(cls, pattern: str) -> RouteGroup:
        """with Route.domain('{account}.example.com').group(): ..."""
        return RouteGroup(cls.router).domain(pattern)

    @classmethod
    def controller(cls, controller: Any) -> RouteGroup:
        return RouteGroup(cls.router).controller(controller)

    @classmethod
    def scopeBindings(cls) -> RouteGroup:
        return RouteGroup(cls.router).scopeBindings()

    @classmethod
    def where(cls, name: str | dict[str, str], expression: str | None = None) -> RouteGroup:
        return RouteGroup(cls.router).where(name, expression)

    @classmethod
    def group(cls, **attributes: Any) -> RouteGroup:
        return cls.router.group(**attributes)

    # Constraints and bindings ------------------------------------------------------------------------

    @classmethod
    def pattern(cls, name: str, expression: str) -> None:
        """Every route with this parameter must match the regex: Route.pattern('id', '[0-9]+')."""
        cls.router.patterns[name] = expression

    @classmethod
    def patterns(cls, patterns: dict[str, str]) -> None:
        cls.router.patterns.update(patterns)

    @classmethod
    def bind(cls, name: str, resolver: Callable[..., Any]) -> None:
        """Resolve a parameter yourself: Route.bind('user', lambda value: User.where('name', value).firstOrFail())."""
        cls.router.binders[name] = resolver

    @classmethod
    def model(cls, name: str, modelClass: type, missing: Callable[..., Any] | None = None) -> None:
        """Bind a parameter to a model even when the action does not type-hint it."""
        cls.router.models[name] = (modelClass, missing)

    # The current route ------------------------------------------------------------------------------

    @classmethod
    def current(cls) -> RouteDefinition | None:
        from venom.foundation.context import context

        return context().get("route")

    @classmethod
    def currentRouteName(cls) -> str | None:
        route = cls.current()
        return route.routeName if route is not None else None

    @classmethod
    def currentRouteAction(cls) -> str | None:
        route = cls.current()
        return route.actionName() if route is not None else None

    @classmethod
    def currentRouteNamed(cls, *patterns: str) -> bool:
        name = cls.currentRouteName()
        return name is not None and any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)

    @classmethod
    def has(cls, *names: str) -> bool:
        return all(cls.router.byName(name) is not None for name in names)


class RedirectAction:
    """The action behind Route.redirect: plain data, so route:cache can store it."""

    def __init__(this, target: str, status: int = 302) -> None:
        this.target = target
        this.status = status

    def __call__(this) -> Any:
        from venom.http.response import redirect

        return redirect(this.target, this.status)


class ViewAction:
    """The action behind Route.view."""

    def __init__(this, name: str, data: dict | None = None, status: int = 200) -> None:
        this.viewName = name
        this.data = dict(data or {})
        this.status = status

    def __call__(this) -> Any:
        from venom.view import view

        rendered = view(this.viewName, this.data)
        return rendered if this.status == 200 else (rendered, this.status)


# A route parameter: {post}, {page?} (optional), {id:int} (typed), {post:slug} (bound by slug), {id:int?}
PARAMETER = re.compile(r"\{(\w+)(?::(\w+))?(\?)?\}")


def parameterNames(uri: str) -> list[str]:
    return [match.group(1) for match in PARAMETER.finditer(uri)]


def domainParameterNames(domain: str | None) -> list[str]:
    return parameterNames(domain) if domain else []


def optionalParameters(uri: str) -> list[str]:
    return [match.group(1) for match in PARAMETER.finditer(uri) if match.group(3)]


def expandUri(uri: str) -> list[str]:
    """The paths a route answers, longest first. Trailing optional parameters may be left off, as
    in Laravel: /users/{name?} answers /users/ada and /users. Starlette sees plain {name}, or
    {id:int} when the parameter is typed; a binding field like {post:slug} is Venom's, not Starlette's."""
    def plain(path: str) -> str:
        def replace(match: re.Match) -> str:
            kind = match.group(2)
            return "{" + match.group(1) + (f":{kind}" if kind in PARAMETER_TYPES else "") + "}"

        return PARAMETER.sub(replace, path)

    variants = [plain(uri)]
    segments = uri.rstrip("/").split("/")
    while segments and PARAMETER.fullmatch(segments[-1]) and PARAMETER.fullmatch(segments[-1]).group(3):
        segments.pop()
        variants.append(plain("/".join(segments)) or "/")
    return variants


def domainRegex(domain: str) -> re.Pattern:
    """'{account}.example.com' as a regex with a named group per parameter."""
    pattern = ""
    position = 0
    for match in PARAMETER.finditer(domain):
        pattern += re.escape(domain[position:match.start()])
        pattern += f"(?P<{match.group(1)}>[^.]+)"
        position = match.end()
    pattern += re.escape(domain[position:])
    return re.compile(pattern, re.IGNORECASE)


def fillDomain(domain: str, params: dict[str, Any]) -> str:
    def fill(match: re.Match) -> str:
        name = match.group(1)
        if params.get(name) is None:
            raise ValueError(f"Missing required parameter for the route's domain: {name}.")
        return str(routeKeyOf(params.pop(name)))

    return PARAMETER.sub(fill, domain)


def routeKeyOf(value: Any, bindingField: str | None = None) -> Any:
    """The URL value for a route parameter: a model gives its route key (or the binding field)."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if bindingField:
        return getattr(value, bindingField, value)
    getRouteKey = getattr(value, "getRouteKey", None)
    if callable(getRouteKey):
        return getRouteKey()
    return getattr(value, "id", value)


def fillUri(uri: str, params: dict[str, Any] | None, bindingFields: dict[str, str] | None = None,
            skip: list[str] | None = None) -> str:
    """The route's path with its parameters filled. A missing optional parameter is left off, a missing
    required one is an error, and parameters the route does not have become the query string."""
    from urllib.parse import urlencode

    remaining = dict(params or {})
    for name in skip or []:
        remaining.pop(name, None)
    fields = bindingFields or {}
    missing: list[str] = []

    def fill(match: re.Match) -> str:
        name, _type, optional = match.groups()
        if name in remaining and remaining[name] is not None:
            return str(routeKeyOf(remaining.pop(name), fields.get(name)))
        remaining.pop(name, None)
        if optional:
            return ""
        missing.append(name)
        return match.group(0)

    filled = PARAMETER.sub(fill, uri)
    if missing:
        raise ValueError(f"Missing required parameter{'s' if len(missing) > 1 else ''} for the route: {', '.join(missing)}.")
    filled = re.sub(r"/{2,}", "/", filled)
    if len(filled) > 1:
        filled = filled.rstrip("/")
    query = urlencode({key: routeKeyOf(value) for key, value in remaining.items() if value is not None}, doseq=True)
    return f"{filled}?{query}" if query else filled


def _joinPrefix(left: str, right: str) -> str:
    left = left.strip("/")
    right = right.strip("/")
    joined = "/".join(part for part in (left, right) if part)
    return f"/{joined}" if joined else ""


def _listOf(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _singular(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("ses") or word.endswith("xes"):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word

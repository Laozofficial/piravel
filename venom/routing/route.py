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


@dataclass
class RouteDefinition:
    methods: list[str]
    uri: str
    action: Any
    middlewares: list[str] = field(default_factory=list)
    routeName: str | None = None
    namePrefix: str = ""
    excludedMiddlewares: list[str] = field(default_factory=list)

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


class RouteGroup:
    """Pending group attributes. Enter it with `with ... .group():`."""

    def __init__(this, router: "Router", prefix: str = "", middlewares: list[str] | None = None,
                 namePrefix: str = ""):
        this.router = router
        this._prefix = prefix
        this._middlewares = list(middlewares or [])
        this._namePrefix = namePrefix

    def prefix(this, prefix: str) -> "RouteGroup":
        this._prefix = _joinPrefix(this._prefix, prefix)
        return this

    def middleware(this, *names: str) -> "RouteGroup":
        this._middlewares.extend(names)
        return this

    def name(this, prefix: str) -> "RouteGroup":
        this._namePrefix += prefix
        return this

    def group(this) -> "RouteGroup":
        return this

    def __enter__(this) -> "RouteGroup":
        this.router._stack.append(this)
        return this

    def __exit__(this, *_exceptionInfo: object) -> None:
        this.router._stack.pop()


class ResourceRegistration:
    def __init__(this, router: "Router", name: str, controller: Any, actions: list[str],
                 shallowAllowed: bool = True):
        this.router = router
        this.resourceName = name
        this.controller = controller
        this._actions = list(actions)
        this._registered: list[RouteDefinition] = []
        this._register()

    def _register(this) -> None:
        for route in this._registered:
            this.router.routes.remove(route)
        this._registered = []
        segments = this.resourceName.split(".")
        base = ""
        for segment in segments[:-1]:
            base += f"/{segment}/{{{_singular(segment)}}}"
        last = segments[-1]
        param = _singular(last)
        for action, methods, suffix, name in _RESOURCE_ACTIONS:
            if action not in this._actions:
                continue
            uri = f"{base}/{last}{suffix.replace('{param}', '{' + param + '}')}"
            route = this.router.add(methods, uri, [this.controller, action])
            route.name(f"{this.resourceName}.{name}")
            this._registered.append(route)

    def only(this, actions: list[str]) -> "ResourceRegistration":
        this._actions = [action for action in this._actions if action in actions]
        this._register()
        return this

    def exclude(this, actions: list[str]) -> "ResourceRegistration":
        """Laravel's except(); `except` is a Python keyword."""
        this._actions = [action for action in this._actions if action not in actions]
        this._register()
        return this

    def names(this, names: dict[str, str]) -> "ResourceRegistration":
        for route in this._registered:
            action = route.routeName.rsplit(".", 1)[-1] if route.routeName else ""
            if action in names:
                route.routeName = names[action]
        return this

    def middleware(this, *names: str) -> "ResourceRegistration":
        for route in this._registered:
            route.middleware(*names)
        return this


class Router:
    def __init__(this) -> None:
        this.routes: list[RouteDefinition] = []
        this.fallbackAction: Any = None
        this._stack: list[RouteGroup] = []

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
        route = RouteDefinition(methods=[method.upper() for method in methods], uri=full, action=action,
                                middlewares=list(middlewares), namePrefix=namePrefix)
        this.routes.append(route)
        return route

    def group(this, **attributes: Any) -> RouteGroup:
        return RouteGroup(this, attributes.get("prefix", ""), attributes.get("middleware"),
                          attributes.get("name", ""))

    def byName(this, name: str) -> RouteDefinition | None:
        return next((route for route in this.routes if route.routeName == name), None)

    def url(this, name: str, params: dict[str, Any] | None = None) -> str:
        route = this.byName(name)
        if route is None:
            raise LookupError(f"Route [{name}] not defined.")
        return fillUri(route.uri, params)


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
        from venom.http.response import redirect

        return cls.router.add(["GET", "HEAD"], fromUri, lambda: redirect(toUri, status))

    @classmethod
    def view(cls, uri: str, name: str, data: dict | None = None) -> RouteDefinition:
        from venom.view import view

        return cls.router.add(["GET", "HEAD"], uri, lambda: view(name, data or {}))

    @classmethod
    def resource(cls, name: str, controller: Any) -> ResourceRegistration:
        return ResourceRegistration(cls.router, name, controller, [action for action, *_rest in _RESOURCE_ACTIONS])

    @classmethod
    def apiResource(cls, name: str, controller: Any) -> ResourceRegistration:
        return ResourceRegistration(cls.router, name, controller, _API_ACTIONS)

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
    def name(cls, prefix: str) -> RouteGroup:
        return RouteGroup(cls.router).name(prefix)

    @classmethod
    def group(cls, **attributes: Any) -> RouteGroup:
        return cls.router.group(**attributes)


# A route parameter: {post}, {page?} (optional), {id:int} (typed), {id:int?}
PARAMETER = re.compile(r"\{(\w+)(?::(\w+))?(\?)?\}")


def parameterNames(uri: str) -> list[str]:
    return [match.group(1) for match in PARAMETER.finditer(uri)]


def optionalParameters(uri: str) -> list[str]:
    return [match.group(1) for match in PARAMETER.finditer(uri) if match.group(3)]


def expandUri(uri: str) -> list[str]:
    """The paths a route answers, longest first. Trailing optional parameters may be left off, as
    in Laravel: /users/{name?} answers /users/ada and /users. Starlette sees plain {name}."""
    def plain(path: str) -> str:
        return PARAMETER.sub(lambda match: "{" + match.group(1) + (f":{match.group(2)}" if match.group(2) else "") + "}", path)

    variants = [plain(uri)]
    segments = uri.rstrip("/").split("/")
    while segments and PARAMETER.fullmatch(segments[-1]) and PARAMETER.fullmatch(segments[-1]).group(3):
        segments.pop()
        variants.append(plain("/".join(segments)) or "/")
    return variants


def fillUri(uri: str, params: dict[str, Any] | None) -> str:
    """The route's path with its parameters filled. A missing optional parameter is left off, a missing
    required one is an error, and parameters the route does not have become the query string."""
    from urllib.parse import urlencode

    remaining = dict(params or {})
    missing: list[str] = []

    def fill(match: re.Match) -> str:
        name, _type, optional = match.groups()
        if name in remaining and remaining[name] is not None:
            return str(remaining.pop(name))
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
    query = urlencode({key: value for key, value in remaining.items() if value is not None}, doseq=True)
    return f"{filled}?{query}" if query else filled


def _joinPrefix(left: str, right: str) -> str:
    left = left.strip("/")
    right = right.strip("/")
    joined = "/".join(part for part in (left, right) if part)
    return f"/{joined}" if joined else ""


def _singular(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("ses") or word.endswith("xes"):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word

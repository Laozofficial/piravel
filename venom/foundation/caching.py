"""The files `venom optimize` writes to bootstrap/cache, and how the application reads them back.

* config.json: the merged configuration, so config/*.py is not executed at boot.
* routes.json: every route, so the routes files are not executed. Only routes whose actions
  are controllers (or Route.redirect / Route.view) can be cached; a closure cannot be
  written to a file, so route:cache stops with an error naming the route, as Laravel does.
* events.json: the listeners found in app/Listeners, so they are not discovered again.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any


class CacheError(RuntimeError):
    pass


# Config -----------------------------------------------------------------------------------------------

def writeConfigCache(path: Path, values: dict[str, Any]) -> None:
    _ensureSerializable(values, "")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values, indent=2, sort_keys=True), encoding="utf-8")


def _ensureSerializable(value: Any, keyPath: str) -> None:
    if value is None or isinstance(value, (str, int, float, bool)):
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CacheError(f"Your configuration files are not serializable: the key {key!r} under "
                                 f"[{keyPath or 'config'}] is not a string.")
            _ensureSerializable(item, f"{keyPath}.{key}" if keyPath else key)
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _ensureSerializable(item, f"{keyPath}.{index}")
        return
    raise CacheError(f"Your configuration files are not serializable: config('{keyPath}') is a "
                     f"{type(value).__name__}. Use plain strings, numbers, lists and dicts in config files "
                     f"(a class can be named by its dotted path).")


def readJson(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# Routes -----------------------------------------------------------------------------------------------

def serializeRoutes(routes: list[Any], fallbackAction: Any = None) -> dict[str, Any]:
    from venom.routing.route import Route

    entries = [serializeRoute(route) for route in routes if not route.isInternal]
    fallback = _serializeAction(fallbackAction, "the fallback route") if fallbackAction is not None else None
    return {"routes": entries, "fallback": fallback, "patterns": dict(Route.router.patterns)}


def serializeRoute(route: Any) -> dict[str, Any]:
    from venom.routing.route import Route

    label = f"[{'|'.join(route.methods)}] {route.uri}"
    if route.missingCallback is not None:
        raise CacheError(f"Unable to prepare route {label} for serialization. Its missing() callback is a closure.")
    return {
        "methods": route.methods,
        "uri": route.uri,
        "action": _serializeAction(route.action, f"route {label}"),
        "middlewares": [_serializeMiddleware(item, label) for item in route.middlewares],
        "excludedMiddlewares": [_serializeMiddleware(item, label) for item in route.excludedMiddlewares],
        "name": route.routeName,
        "wheres": Route.router.constraintsFor(route),
        "domain": route.domainPattern,
        "scopeBindings": route.scopeBindingsFlag,
        "withTrashed": route.withTrashedFlag,
        "defaults": route.defaultValues,
    }


def _serializeAction(action: Any, label: str) -> Any:
    from venom.routing.route import RedirectAction, ViewAction

    if isinstance(action, str):
        return {"string": action}
    if isinstance(action, RedirectAction):
        return {"redirect": action.target, "status": action.status}
    if isinstance(action, ViewAction):
        try:
            json.dumps(action.data)
        except TypeError as error:
            raise CacheError(f"Unable to prepare {label} for serialization. Its view data is not serializable.") from error
        return {"view": action.viewName, "data": action.data, "status": action.status}
    if isinstance(action, (list, tuple)) and len(action) == 2 and isinstance(action[0], type):
        return {"controller": _dotted(action[0], label), "method": action[1]}
    if isinstance(action, type):
        return {"controller": _dotted(action, label)}
    from venom.foundation.health import HealthCheck

    if isinstance(action, HealthCheck):
        return {"health": True}
    raise CacheError(f"Unable to prepare {label} for serialization. Uses Closure. Move the closure into a "
                     f"controller action to cache routes, or skip route:cache.")


def _serializeMiddleware(item: Any, label: str) -> Any:
    if isinstance(item, str):
        return item
    if isinstance(item, type):
        return {"class": _dotted(item, f"middleware of route {label}")}
    raise CacheError(f"Unable to prepare route {label} for serialization. Its middleware {item!r} is not a class or name.")


def _dotted(target: type, label: str) -> str:
    module = target.__module__
    if "<locals>" in target.__qualname__ or module in ("__main__",) or module.startswith("routes."):
        raise CacheError(f"Unable to prepare {label} for serialization. {target.__qualname__} is defined in "
                         f"{module}, which cannot be imported again; move it to app/.")
    return f"{module}.{target.__qualname__}"


def importDotted(dotted: str) -> Any:
    """'app.Http.Controllers.PostController.PostController' back to the class, trying the longest module."""
    parts = dotted.split(".")
    for split in range(len(parts) - 1, 0, -1):
        try:
            target: Any = importlib.import_module(".".join(parts[:split]))
        except ModuleNotFoundError:
            continue
        try:
            for attribute in parts[split:]:
                target = getattr(target, attribute)
        except AttributeError:
            continue
        return target
    raise CacheError(f"[{dotted}] in the route cache could not be imported. Run `venom route:clear`.")


def restoreRoutes(data: dict[str, Any]) -> None:
    """Register the cached routes on the router, as the routes files would have."""
    from venom.routing.route import Route

    router = Route.router
    router.patterns.update(data.get("patterns") or {})
    for entry in data.get("routes", []):
        route = router.add(entry["methods"], entry["uri"], _restoreAction(entry["action"]))
        route.methods = list(entry["methods"])
        route.middlewares = [_restoreMiddleware(item) for item in entry.get("middlewares", [])]
        route.excludedMiddlewares = [_restoreMiddleware(item) for item in entry.get("excludedMiddlewares", [])]
        route.routeName = entry.get("name")
        route.wheres = dict(entry.get("wheres") or {})
        route.domainPattern = entry.get("domain")
        route.scopeBindingsFlag = entry.get("scopeBindings")
        route.withTrashedFlag = bool(entry.get("withTrashed"))
        route.defaultValues = dict(entry.get("defaults") or {})
    if data.get("fallback") is not None:
        router.fallbackAction = _restoreAction(data["fallback"])


def _restoreAction(action: dict[str, Any]) -> Any:
    from venom.routing.route import RedirectAction, ViewAction

    if "string" in action:
        return action["string"]
    if "redirect" in action:
        return RedirectAction(action["redirect"], int(action.get("status", 302)))
    if "view" in action:
        return ViewAction(action["view"], action.get("data") or {}, int(action.get("status", 200)))
    if "health" in action:
        from venom.foundation.health import HealthCheck

        return HealthCheck()
    controller = importDotted(action["controller"])
    return [controller, action["method"]] if "method" in action else controller


def _restoreMiddleware(item: Any) -> Any:
    return importDotted(item["class"]) if isinstance(item, dict) else item


# Events -----------------------------------------------------------------------------------------------

def discoveredListeners(folder: Path, packageName: str = "app.Listeners") -> dict[str, list[str]]:
    """What event discovery finds in app/Listeners, as dotted names: {event: [listener, ...]}."""
    import inspect

    from venom.events import _eventFromSignature

    found: dict[str, list[str]] = {}
    if not folder.is_dir():
        return found
    for file in sorted(folder.rglob("*.py")):
        if file.name.startswith("_"):
            continue
        relative = file.relative_to(folder).with_suffix("")
        module = importlib.import_module(".".join([packageName, *relative.parts]))
        for _name, candidate in inspect.getmembers(module, inspect.isclass):
            if candidate.__module__ != module.__name__ or not hasattr(candidate, "handle"):
                continue
            eventClass = _eventFromSignature(candidate.handle)
            if eventClass is not None:
                eventName = f"{eventClass.__module__}.{eventClass.__qualname__}"
                found.setdefault(eventName, []).append(f"{candidate.__module__}.{candidate.__qualname__}")
    return found


def restoreListeners(data: dict[str, list[str]]) -> None:
    from venom.events import Event

    for eventName, listeners in data.items():
        eventClass = importDotted(eventName)
        for listener in listeners:
            Event.listen(eventClass, importDotted(listener))

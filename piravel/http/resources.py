"""API resources, Laravel's way: a layer between models and the JSON an API returns.

    class UserResource(JsonResource):
        def toArray(this, request):
            return {
                'id': this.id,
                'name': this.name,
                'email': this.when(request.user() and request.user().isAdmin(), this.email),
                'posts': PostResource.collection(this.whenLoaded('posts')),
                'posts_count': this.whenCounted('posts'),
                **this.mergeWhen(this.isAdmin(), {'role': this.role}),
            }

    return UserResource(user)                              # {"data": {...}}
    return UserResource.collection(User.paginate(15))      # {"data": [...], "links": {...}, "meta": {...}}
    return UserResource(user).additional({'meta': {...}}).response().setStatusCode(201)
"""

from __future__ import annotations

import datetime as dt
import decimal
import enum
import json
import uuid
from typing import Any, Callable, Iterable

from starlette.responses import JSONResponse


class MissingValue:
    """What when() and friends return when the condition fails; the key disappears from the output."""

    _instance: "MissingValue | None" = None

    def __new__(cls) -> "MissingValue":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(this) -> bool:
        return False

    def __repr__(this) -> str:
        return "MissingValue"

    def isMissing(this) -> bool:
        return True


MISSING = MissingValue()


class MergeValue:
    """Spread into a resource dict with **: {'id': 1, **this.merge({...})}. Kept as a class for parity."""

    def __init__(this, data: Any) -> None:
        this.data = data


def jsonable(value: Any) -> Any:
    """Turn anything a controller hands back into plain JSON values: models, collections, paginators,
    resources, dates, decimals, enums, UUIDs, sets and bytes."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, MissingValue):
        return None
    if isinstance(value, JsonResource):
        return jsonable(value.resolve())
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items() if not isinstance(item, MissingValue)}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [jsonable(item) for item in value if not isinstance(item, MissingValue)]
    if isinstance(value, dt.datetime):
        if hasattr(value, "toJSON"):
            return value.toJSON()
        if value.tzinfo is not None:
            value = value.astimezone(dt.timezone.utc)
            return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond:06d}Z"
        return value.isoformat()
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, enum.Enum):
        return jsonable(value.value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    for name in ("toArray", "toDict", "jsonSerialize"):
        method = getattr(value, name, None)
        if callable(method):
            return jsonable(method())
    if hasattr(value, "__iter__"):
        return [jsonable(item) for item in value]
    return str(value)


class PiravelJsonResponse(JSONResponse):
    """A JSONResponse that understands models, collections, paginators, resources and dates."""

    def render(this, content: Any) -> bytes:
        return json.dumps(jsonable(content), ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


class ResourceResponse:
    """What resource.response() returns: chain status and headers, then it turns into a real response."""

    def __init__(this, resource: "JsonResource", request: Any = None) -> None:
        this.resource = resource
        this.request = request
        this.statusCode: int | None = None
        this.headersMap: dict[str, str] = {}

    def setStatusCode(this, status: int) -> "ResourceResponse":
        this.statusCode = status
        return this

    def status(this, status: int) -> "ResourceResponse":
        return this.setStatusCode(status)

    def header(this, name: str, value: str) -> "ResourceResponse":
        this.headersMap[name] = value
        return this

    def withHeaders(this, headers: dict[str, str]) -> "ResourceResponse":
        this.headersMap.update(headers)
        return this

    def toResponse(this) -> JSONResponse:
        request = this.request if this.request is not None else _currentRequest()
        payload = this.resource.toPayload(request)
        status = this.statusCode or this.resource._defaultStatus()
        response = PiravelJsonResponse(payload, status_code=status, headers=this.headersMap or None)
        this.resource.withResponse(request, response)
        return response


def _currentRequest() -> Any:
    try:
        from piravel.foundation.context import context

        return context().request
    except Exception:  # noqa: BLE001
        return None


class JsonResource:
    """Wraps one model (or dict, or object). Attribute access falls through to it: this.id, this.name."""

    wrap: str | None = "data"
    preserveKeys = False
    _wrapping: dict[type, str | None] = {}

    def __init__(this, resource: Any) -> None:
        object.__setattr__(this, "resource", resource)
        object.__setattr__(this, "additionalData", {})
        object.__setattr__(this, "withData", {})

    # Creating -----------------------------------------------------------------------------------------

    @classmethod
    def make(cls, resource: Any) -> "JsonResource":
        return cls(resource)

    @classmethod
    def collection(cls, resources: Any) -> "AnonymousResourceCollection":
        return AnonymousResourceCollection(resources, cls)

    @classmethod
    def withoutWrapping(cls) -> None:
        JsonResource._wrapping[cls] = None
        for subclass in _allSubclasses(cls):
            JsonResource._wrapping[subclass] = None

    @classmethod
    def wrapWith(cls, key: str | None) -> None:
        JsonResource._wrapping[cls] = key

    @classmethod
    def wrapper(cls) -> str | None:
        for klass in cls.__mro__:
            if klass in JsonResource._wrapping:
                return JsonResource._wrapping[klass]
        return cls.wrap

    @classmethod
    def resetWrapping(cls) -> None:
        JsonResource._wrapping = {}

    # Attribute access -------------------------------------------------------------------------------

    def __getattr__(this, name: str) -> Any:
        resource = object.__getattribute__(this, "resource")
        if isinstance(resource, dict):
            if name in resource:
                return resource[name]
            raise AttributeError(f"{type(this).__name__}: the wrapped dict has no key {name}")
        try:
            return getattr(resource, name)
        except AttributeError:
            # Laravel's resources read a model attribute that is not set as null; so do these.
            if hasattr(resource, "getAttribute") and not name.startswith("_"):
                return resource.getAttribute(name)
            raise

    def __getitem__(this, key: str) -> Any:
        resource = object.__getattribute__(this, "resource")
        return resource[key] if isinstance(resource, dict) else getattr(resource, key)

    def __contains__(this, key: str) -> bool:
        resource = object.__getattribute__(this, "resource")
        if isinstance(resource, dict):
            return key in resource
        return hasattr(resource, key)

    # What it becomes --------------------------------------------------------------------------------

    def toArray(this, request: Any) -> Any:
        resource = this.resource
        if resource is None:
            return {}
        if isinstance(resource, dict):
            return dict(resource)
        for name in ("toArray", "toDict"):
            method = getattr(resource, name, None)
            if callable(method):
                return method()
        return vars(resource) if hasattr(resource, "__dict__") else resource

    def with_(this, request: Any) -> dict[str, Any]:
        """Top-level keys beside the wrapped data. Named with_ because `with` is a keyword."""
        return {}

    def additional(this, data: dict[str, Any]) -> "JsonResource":
        this.additionalData.update(data)
        return this

    def withResponse(this, request: Any, response: Any) -> None:
        """Adjust the outgoing response: headers, cookies. Override in a subclass."""

    def resolve(this, request: Any = None) -> Any:
        request = request if request is not None else _currentRequest()
        return _filter(this.toArray(request), request)

    def wrapperKey(this) -> str | None:
        """The key the data is wrapped in for this response; None for no wrapping."""
        return type(this).wrapper()

    def toPayload(this, request: Any = None) -> Any:
        request = request if request is not None else _currentRequest()
        data = this.resolve(request)
        wrapper = this.wrapperKey()
        extra = {**_filter(this.with_(request), request), **_filter(this.additionalData, request)}
        if wrapper and not (isinstance(data, dict) and wrapper in data and not extra):
            payload: Any = {wrapper: data}
        else:
            payload = data
        if extra:
            if not isinstance(payload, dict):
                payload = {wrapper or "data": payload}
            payload = _mergeRecursive(payload, extra)
        return jsonable(payload)

    def response(this, request: Any = None) -> ResourceResponse:
        return ResourceResponse(this, request)

    def toResponse(this) -> JSONResponse:
        return this.response().toResponse()

    def toJson(this) -> str:
        return json.dumps(this.toPayload())

    def jsonSerialize(this) -> Any:
        return this.resolve()

    def _defaultStatus(this) -> int:
        resource = this.resource
        if getattr(resource, "wasRecentlyCreated", False):
            return 201
        return 200

    # Conditional attributes ---------------------------------------------------------------------------

    def when(this, condition: Any, value: Any = True, default: Any = MISSING) -> Any:
        decided = condition() if callable(condition) and not isinstance(condition, bool) else condition
        if decided:
            return value() if callable(value) and not isinstance(value, (JsonResource, type)) else value
        return default() if callable(default) and not isinstance(default, MissingValue) else default

    def unless(this, condition: Any, value: Any = True, default: Any = MISSING) -> Any:
        decided = condition() if callable(condition) and not isinstance(condition, bool) else condition
        return this.when(not decided, value, default)

    def whenNotNull(this, value: Any, default: Any = MISSING) -> Any:
        return this.when(value is not None, value, default)

    def whenNull(this, value: Any, default: Any = MISSING) -> Any:
        return this.when(value is None, value, default)

    def whenHas(this, attribute: str, value: Any = MISSING, default: Any = MISSING) -> Any:
        resource = this.resource
        if isinstance(resource, dict):
            present = attribute in resource
            current = resource.get(attribute)
        else:
            attributes = getattr(resource, "attributes", None)
            present = attribute in attributes if isinstance(attributes, dict) else hasattr(resource, attribute)
            current = attributes.get(attribute) if isinstance(attributes, dict) else getattr(resource, attribute, None)
        if not present:
            return default
        if isinstance(value, MissingValue):
            return current
        return value(current) if callable(value) else value

    def whenLoaded(this, relationship: str, value: Any = MISSING, default: Any = MISSING) -> Any:
        resource = this.resource
        loaded = getattr(resource, "relationLoaded", None)
        if not callable(loaded) or not loaded(relationship):
            return default
        related = resource.relations[relationship] if hasattr(resource, "relations") else getattr(resource, relationship)
        if isinstance(value, MissingValue):
            return related
        if related is None:
            return None
        return value(related) if callable(value) and not isinstance(value, type) else value

    def whenCounted(this, relationship: str, value: Any = MISSING, default: Any = MISSING) -> Any:
        attribute = f"{_snake(relationship)}_count"
        attributes = getattr(this.resource, "attributes", {}) if not isinstance(this.resource, dict) else this.resource
        if attribute not in attributes:
            return default
        count = attributes[attribute]
        if isinstance(value, MissingValue):
            return count
        return value(count) if callable(value) else value

    def whenAggregated(this, relationship: str, column: str, aggregate: str, value: Any = MISSING, default: Any = MISSING) -> Any:
        attribute = f"{_snake(relationship)}_{aggregate}_{column}"
        attributes = getattr(this.resource, "attributes", {}) if not isinstance(this.resource, dict) else this.resource
        if attribute not in attributes:
            return default
        current = attributes[attribute]
        if isinstance(value, MissingValue):
            return current
        return value(current) if callable(value) else value

    def whenPivotLoaded(this, table: str, value: Any, default: Any = MISSING) -> Any:
        return this.whenPivotLoadedAs("pivot", table, value, default)

    def whenPivotLoadedAs(this, accessor: str, table: str, value: Any, default: Any = MISSING) -> Any:
        pivot = getattr(this.resource, accessor, None)
        if pivot is None:
            return default
        pivotTable = getattr(pivot, "table", None) or getattr(pivot, "tableName", None)
        if pivotTable is not None and pivotTable != table:
            return default
        return value() if callable(value) else value

    def merge(this, data: Any) -> dict[str, Any]:
        return this.mergeWhen(True, data)

    def mergeWhen(this, condition: Any, data: Any, default: Any = None) -> dict[str, Any]:
        decided = condition() if callable(condition) and not isinstance(condition, bool) else condition
        chosen = data if decided else default
        if callable(chosen):
            chosen = chosen()
        return dict(chosen or {})

    def mergeUnless(this, condition: Any, data: Any, default: Any = None) -> dict[str, Any]:
        decided = condition() if callable(condition) and not isinstance(condition, bool) else condition
        return this.mergeWhen(not decided, data, default)

    def attributes(this, names: Iterable[str]) -> dict[str, Any]:
        """{**this.attributes(['id', 'email'])}: only the listed model attributes."""
        resource = this.resource
        source = resource if isinstance(resource, dict) else getattr(resource, "attributes", {})
        return {name: (source[name] if isinstance(resource, dict) else resource.getAttribute(name)) for name in names if name in source}


class ResourceCollection(JsonResource):
    """A list of resources. Subclass and set `collects = UserResource`, or use UserResource.collection(...)."""

    collects: type[JsonResource] | None = None

    def __init__(this, resource: Any) -> None:
        super().__init__(resource)
        object.__setattr__(this, "paginator", resource if _isPaginator(resource) else None)
        object.__setattr__(this, "collection", this._collect(resource))

    def _resourceClass(this) -> type[JsonResource] | None:
        if this.collects is not None:
            return this.collects
        name = type(this).__name__
        if name.endswith("Collection") and name != "ResourceCollection" and name != "AnonymousResourceCollection":
            guessed = _guessResourceClass(type(this), name[: -len("Collection")])
            if guessed is not None:
                return guessed
        return None

    def _collect(this, resource: Any) -> list[Any]:
        if isinstance(resource, MissingValue) or resource is None:
            return []
        items = list(resource.getCollection() if hasattr(resource, "getCollection") else resource)
        resourceClass = this._resourceClass()
        if resourceClass is None:
            return items
        return [item if isinstance(item, JsonResource) else resourceClass(item) for item in items]

    def count(this) -> int:
        return len(this.collection)

    def __len__(this) -> int:
        return len(this.collection)

    def __iter__(this) -> Any:
        return iter(this.collection)

    def toArray(this, request: Any) -> Any:
        return [item.resolve(request) if isinstance(item, JsonResource) else jsonable(item) for item in this.collection]

    def resolve(this, request: Any = None) -> Any:
        if isinstance(this.resource, MissingValue):
            return MISSING
        request = request if request is not None else _currentRequest()
        return _filter(this.toArray(request), request)

    def paginationInformation(this, request: Any, paginated: dict[str, Any], default: dict[str, Any]) -> dict[str, Any]:
        """Override to reshape the links and meta Laravel adds to a paginated collection."""
        return default

    def toPayload(this, request: Any = None) -> Any:
        request = request if request is not None else _currentRequest()
        payload = super().toPayload(request)
        if this.paginator is None:
            return payload
        paginated = this.paginator.toDict()
        default = {
            "links": {
                "first": paginated.get("first_page_url"),
                "last": paginated.get("last_page_url"),
                "prev": paginated.get("prev_page_url"),
                "next": paginated.get("next_page_url"),
            },
            "meta": {key: value for key, value in paginated.items()
                     if key not in {"data", "first_page_url", "last_page_url", "prev_page_url", "next_page_url"}},
        }
        if "last_page_url" not in paginated:
            del default["links"]["last"]
        information = this.paginationInformation(request, paginated, default)
        if not isinstance(payload, dict):
            payload = {this.wrapperKey() or "data": payload}
        return jsonable(_mergeRecursive(payload, information))

    def _defaultStatus(this) -> int:
        return 200


class AnonymousResourceCollection(ResourceCollection):
    def __init__(this, resource: Any, collects: type[JsonResource]) -> None:
        object.__setattr__(this, "collectsClass", collects)
        super().__init__(resource)

    def _resourceClass(this) -> type[JsonResource] | None:
        return this.collectsClass

    def wrapperKey(this) -> str | None:
        return this.collectsClass.wrapper()


def _isPaginator(value: Any) -> bool:
    return hasattr(value, "getCollection") and hasattr(value, "currentPage") and hasattr(value, "toDict")


def _filter(data: Any, request: Any) -> Any:
    """Drop MissingValue entries, resolve nested resources, and spread MergeValue."""
    if isinstance(data, JsonResource):
        resolved = data.resolve(request)
        return MISSING if isinstance(resolved, MissingValue) else resolved
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, value in data.items():
            if isinstance(value, MergeValue):
                result.update(_filter(value.data, request))
                continue
            filtered = _filter(value, request)
            if isinstance(filtered, MissingValue):
                continue
            result[key] = filtered
        return result
    if isinstance(data, (list, tuple)):
        return [item for item in (_filter(value, request) for value in data) if not isinstance(item, MissingValue)]
    return data


def _mergeRecursive(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _mergeRecursive(merged[key], value)
        else:
            merged[key] = value
    return merged


def _snake(name: str) -> str:
    import re

    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()


def _allSubclasses(cls: type) -> list[type]:
    found = []
    for subclass in cls.__subclasses__():
        found.append(subclass)
        found.extend(_allSubclasses(subclass))
    return found


def _guessResourceClass(collectionClass: type, baseName: str) -> type[JsonResource] | None:
    import importlib
    import sys

    module = sys.modules.get(collectionClass.__module__)
    candidates = [f"{baseName}Resource", baseName]
    for name in candidates:
        found = getattr(module, name, None) if module else None
        if isinstance(found, type) and issubclass(found, JsonResource):
            return found
    package = collectionClass.__module__.rsplit(".", 1)[0] if "." in collectionClass.__module__ else None
    for name in candidates:
        if package is None:
            break
        try:
            imported = importlib.import_module(f"{package}.{name}")
        except ImportError:
            continue
        found = getattr(imported, name, None)
        if isinstance(found, type) and issubclass(found, JsonResource):
            return found
    return None


def bootPagination(app: Any) -> None:
    """Tell snakeorm's paginators which page and path the current request is on."""
    try:
        from snakeorm.pagination import Paginator
    except ImportError:
        return
    if not hasattr(Paginator, "currentPageResolver"):
        return

    def currentPage(pageName: str) -> Any:
        request = _currentRequest()
        return request.query(pageName) if request is not None and hasattr(request, "query") else None

    def currentPath() -> str:
        request = _currentRequest()
        if request is None or not hasattr(request, "root"):
            return "/"
        return request.root() + request.path

    def queryString() -> dict[str, Any]:
        request = _currentRequest()
        return request.query() if request is not None and hasattr(request, "query") else {}

    Paginator.currentPageResolver(currentPage)
    Paginator.currentPathResolver(currentPath)
    Paginator.queryStringResolver(queryString)


__all__ = ["AnonymousResourceCollection", "JsonResource", "MISSING", "MergeValue", "MissingValue", "PiravelJsonResponse",
           "ResourceCollection", "ResourceResponse", "bootPagination", "jsonable"]

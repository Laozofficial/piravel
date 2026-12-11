"""Fluent: a small object around a dict, with dot paths and typed getters.

    settings = Fluent({'user': {'name': 'Ada', 'age': '36'}, 'active': '1'})
    settings.get('user.name')            # 'Ada'
    settings.integer('user.age')         # 36
    settings.boolean('active')           # True
    settings.user                        # {'name': 'Ada', 'age': '36'}
    settings.set('user.email', 'ada@example.com')
    settings.toArray()
"""

from __future__ import annotations

import json
from typing import Any, Iterator

from venom.support.arr import data_get, data_set

_MISSING = object()
_TRUE_VALUES = {"1", "true", "on", "yes"}


class Fluent:
    def __init__(this, attributes: Any = None) -> None:
        object.__setattr__(this, "_attributes", {})
        this.fill(attributes or {})

    # Reading --------------------------------------------------------------------------------------

    def get(this, key: str | None = None, default: Any = None) -> Any:
        """The value at a key or a dot path. A callable default is called only when needed."""
        if key is None:
            return this._attributes
        value = data_get(this._attributes, key, _MISSING)
        if value is _MISSING:
            return default() if callable(default) else default
        return value

    def value(this, key: str, default: Any = None) -> Any:
        """Like get, for a top-level key only: a dot in the key is part of its name."""
        if key in this._attributes:
            return this._attributes[key]
        return default() if callable(default) else default

    def has(this, *keys: Any) -> bool:
        return all(data_get(this._attributes, key, _MISSING) is not _MISSING for key in _flat(keys))

    def hasAny(this, *keys: Any) -> bool:
        return any(data_get(this._attributes, key, _MISSING) is not _MISSING for key in _flat(keys))

    def missing(this, *keys: Any) -> bool:
        return not this.has(*keys)

    def filled(this, *keys: Any) -> bool:
        return all(not _blank(this.get(key)) for key in _flat(keys))

    def isNotFilled(this, *keys: Any) -> bool:
        return all(_blank(this.get(key)) for key in _flat(keys))

    def isEmpty(this) -> bool:
        return not this._attributes

    def isNotEmpty(this) -> bool:
        return bool(this._attributes)

    def all(this, *keys: Any) -> dict[str, Any]:
        wanted = _flat(keys)
        if not wanted:
            return dict(this._attributes)
        return {key: this.get(key) for key in wanted}

    def only(this, *keys: Any) -> dict[str, Any]:
        return {key: this._attributes[key] for key in _flat(keys) if key in this._attributes}

    def except_(this, *keys: Any) -> dict[str, Any]:
        hidden = set(_flat(keys))
        return {key: value for key, value in this._attributes.items() if key not in hidden}

    def scope(this, key: str, default: Any = None) -> "Fluent":
        """A new Fluent around the dict at a key: settings.scope('user').get('name')."""
        inner = this.get(key, default)
        return Fluent(inner if isinstance(inner, dict) else {})

    # Typed reading --------------------------------------------------------------------------------

    def string(this, key: str, default: Any = None) -> str:
        value = this.get(key, default)
        return "" if value is None else str(value)

    def integer(this, key: str, default: int = 0) -> int:
        try:
            return int(float(this.get(key, default)))
        except (TypeError, ValueError):
            return default

    def float(this, key: str, default: float = 0.0) -> float:
        try:
            return float(this.get(key, default))
        except (TypeError, ValueError):
            return default

    def boolean(this, key: str, default: bool = False) -> bool:
        value = this.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value == 1
        return str(value).strip().lower() in _TRUE_VALUES

    def array(this, key: str | None = None) -> list[Any]:
        value = this.get(key)
        if value is None:
            return []
        if isinstance(value, dict):
            return list(value.values())
        return list(value) if isinstance(value, (list, tuple, set)) else [value]

    def collect(this, key: str | None = None) -> Any:
        from venom.support.collection import Collection

        return Collection(this.array(key))

    def date(this, key: str, format: str | None = None) -> Any:
        """The value as a Carbon date, or None when it is blank."""
        from venom.support.carbon import Carbon

        value = this.get(key)
        if _blank(value):
            return None
        return Carbon.createFromFormat(format, str(value)) if format else Carbon.parse(value)

    def enum(this, key: str, enumClass: Any, default: Any = None) -> Any:
        value = this.get(key)
        if _blank(value):
            return default
        try:
            return enumClass(value)
        except ValueError:
            return default

    # Writing --------------------------------------------------------------------------------------

    def set(this, key: str, value: Any) -> "Fluent":
        data_set(this._attributes, key, value)
        return this

    def fill(this, attributes: Any) -> "Fluent":
        source = attributes.toArray() if isinstance(attributes, Fluent) else dict(attributes)
        for key, value in source.items():
            this._attributes[key] = value
        return this

    def forget(this, *keys: Any) -> "Fluent":
        for key in _flat(keys):
            this._attributes.pop(key, None)
        return this

    # Output ---------------------------------------------------------------------------------------

    def getAttributes(this) -> dict[str, Any]:
        return this._attributes

    def toArray(this) -> dict[str, Any]:
        return dict(this._attributes)

    def toDict(this) -> dict[str, Any]:
        return dict(this._attributes)

    def jsonSerialize(this) -> dict[str, Any]:
        return this.toArray()

    def toJson(this, **options: Any) -> str:
        return json.dumps(this._attributes, default=str, **options)

    # Python protocols -----------------------------------------------------------------------------

    def __getattr__(this, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return this._attributes.get(name)

    def __setattr__(this, name: str, value: Any) -> None:
        this._attributes[name] = value

    def __delattr__(this, name: str) -> None:
        this._attributes.pop(name, None)

    def __getitem__(this, key: str) -> Any:
        return this.value(key)

    def __setitem__(this, key: str, value: Any) -> None:
        this._attributes[key] = value

    def __delitem__(this, key: str) -> None:
        this._attributes.pop(key, None)

    def __contains__(this, key: object) -> bool:
        return key in this._attributes

    def __iter__(this) -> Iterator[str]:
        return iter(this._attributes)

    def __len__(this) -> int:
        return len(this._attributes)

    def __bool__(this) -> bool:
        return True

    def __eq__(this, other: object) -> bool:
        if isinstance(other, Fluent):
            return this._attributes == other._attributes
        return isinstance(other, dict) and this._attributes == other

    def __repr__(this) -> str:
        return f"Fluent({this._attributes!r})"


def _flat(keys: tuple[Any, ...]) -> list[Any]:
    flattened: list[Any] = []
    for key in keys:
        if isinstance(key, (list, tuple, set)):
            flattened.extend(key)
        else:
            flattened.append(key)
    return flattened


def _blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def fluent(attributes: Any = None) -> Fluent:
    return Fluent(attributes)

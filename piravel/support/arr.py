"""Arr and the data_* helpers: Laravel's array helpers over Python dicts and lists.

    Arr.get(config, 'database.connections.mysql.host')
    data_get(user, 'profile.address.city', 'Unknown')
    Arr.only(request.all(), ['name', 'email'])
"""

from __future__ import annotations

import random as randomModule
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import urlencode

_MISSING = object()


def _isList(value: Any) -> bool:
    return isinstance(value, (list, tuple))


def _segments(key: Any) -> list[str]:
    if isinstance(key, (list, tuple)):
        return [str(part) for part in key]
    return str(key).split(".")


def _lookup(target: Any, segment: str) -> Any:
    if isinstance(target, Mapping):
        return target.get(segment, _MISSING) if segment in target else target.get(_intOrNone(segment), _MISSING)
    if _isList(target):
        index = _intOrNone(segment)
        if index is None or not (-len(target) <= index < len(target)):
            return _MISSING
        return target[index]
    if hasattr(target, segment):
        found = getattr(target, segment)
        return found() if callable(found) and not isinstance(found, type) and getattr(found, "__self__", None) is target and _takesNoArguments(found) else found
    if hasattr(target, "__getitem__"):
        try:
            return target[segment]
        except (KeyError, IndexError, TypeError):
            return _MISSING
    return _MISSING


def _takesNoArguments(callback: Callable) -> bool:
    import inspect

    try:
        return not any(parameter.default is inspect.Parameter.empty and parameter.kind in (parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD)
                       for parameter in inspect.signature(callback).parameters.values())
    except (TypeError, ValueError):
        return False


def _intOrNone(segment: str) -> int | None:
    try:
        return int(segment)
    except (TypeError, ValueError):
        return None


def _resolve(default: Any) -> Any:
    return default() if callable(default) else default


def data_get(target: Any, key: Any = None, default: Any = None) -> Any:
    """Dot notation with wildcards: data_get(order, 'items.*.price')."""
    if key is None:
        return target
    segments = _segments(key)
    for index, segment in enumerate(segments):
        if segment == "*":
            if isinstance(target, Mapping):
                items = list(target.values())
            elif _isList(target) or hasattr(target, "__iter__") and not isinstance(target, (str, bytes)):
                items = list(target)
            else:
                return _resolve(default)
            remaining = segments[index + 1:]
            collected = [data_get(item, remaining, _MISSING) for item in items]
            collected = [item for item in collected if item is not _MISSING]
            return Arr.collapse(collected) if "*" in remaining else collected
        if segment == "{first}":
            target = Arr.first(target, None, _MISSING)
        elif segment == "{last}":
            target = Arr.last(target, None, _MISSING)
        else:
            target = _lookup(target, segment)
        if target is _MISSING:
            return _resolve(default)
    return target


def data_set(target: Any, key: Any, value: Any, overwrite: bool = True) -> Any:
    segments = _segments(key)
    segment = segments.pop(0)
    if segment == "*":
        items = target.values() if isinstance(target, Mapping) else target
        for item in list(items) if not isinstance(target, Mapping) else []:
            data_set(item, segments, value, overwrite) if segments else None
        if isinstance(target, Mapping):
            for innerKey in list(target.keys()):
                if segments:
                    data_set(target[innerKey], segments, value, overwrite)
                elif overwrite:
                    target[innerKey] = value
        elif not segments and _isList(target):
            for index in range(len(target)):
                if overwrite:
                    target[index] = value
        return target
    if isinstance(target, Mapping):
        if segments:
            if segment not in target or not isinstance(target[segment], (Mapping, list)):
                target[segment] = {}
            data_set(target[segment], segments, value, overwrite)
        elif overwrite or segment not in target:
            target[segment] = value
    elif _isList(target):
        index = _intOrNone(segment)
        if index is None:
            return target
        while len(target) <= index:
            target.append({} if segments else None)
        if segments:
            if not isinstance(target[index], (Mapping, list)):
                target[index] = {}
            data_set(target[index], segments, value, overwrite)
        elif overwrite or target[index] is None:
            target[index] = value
    else:
        if segments:
            if not hasattr(target, segment) or getattr(target, segment) is None:
                setattr(target, segment, {})
            data_set(getattr(target, segment), segments, value, overwrite)
        elif overwrite or not hasattr(target, segment):
            setattr(target, segment, value)
    return target


def data_fill(target: Any, key: Any, value: Any) -> Any:
    return data_set(target, key, value, overwrite=False)


def data_forget(target: Any, key: Any) -> Any:
    segments = _segments(key)
    segment = segments.pop(0)
    if segment == "*":
        items = list(target.values()) if isinstance(target, Mapping) else list(target)
        for item in items:
            if segments:
                data_forget(item, segments)
        return target
    if isinstance(target, Mapping):
        if segments and segment in target:
            data_forget(target[segment], segments)
        elif not segments:
            target.pop(segment, None)
    elif _isList(target):
        index = _intOrNone(segment)
        if index is not None and -len(target) <= index < len(target):
            if segments:
                data_forget(target[index], segments)
            else:
                del target[index]
    elif hasattr(target, segment):
        if segments:
            data_forget(getattr(target, segment), segments)
        else:
            delattr(target, segment)
    return target


def head(items: Iterable[Any]) -> Any:
    return Arr.first(items)


def last(items: Iterable[Any]) -> Any:
    return Arr.last(items)


class Arr:
    @staticmethod
    def accessible(value: Any) -> bool:
        return isinstance(value, (Mapping, list, tuple))

    @staticmethod
    def add(items: dict, key: Any, value: Any) -> dict:
        if Arr.get(items, key) is None:
            Arr.set(items, key, value)
        return items

    @staticmethod
    def collapse(items: Iterable[Any]) -> list:
        collapsed: list = []
        for item in items:
            if isinstance(item, Mapping):
                collapsed.extend(item.values())
            elif _isList(item) or hasattr(item, "__iter__") and not isinstance(item, (str, bytes)):
                collapsed.extend(item)
        return collapsed

    @staticmethod
    def crossJoin(*lists: Iterable[Any]) -> list[list[Any]]:
        import itertools

        return [list(combination) for combination in itertools.product(*lists)]

    @staticmethod
    def divide(items: Mapping) -> tuple[list, list]:
        return list(items.keys()), list(items.values())

    @staticmethod
    def dot(items: Mapping | list, prepend: str = "") -> dict[str, Any]:
        flattened: dict[str, Any] = {}
        pairs = items.items() if isinstance(items, Mapping) else enumerate(items)
        for key, value in pairs:
            if isinstance(value, Mapping) and value:
                flattened.update(Arr.dot(value, f"{prepend}{key}."))
            else:
                flattened[f"{prepend}{key}"] = value
        return flattened

    @staticmethod
    def undot(items: Mapping) -> dict:
        result: dict = {}
        for key, value in items.items():
            Arr.set(result, key, value)
        return result

    @staticmethod
    def except_(items: Mapping, keys: Any) -> dict:
        copy = dict(items)
        Arr.forget(copy, keys)
        return copy

    @staticmethod
    def exists(items: Any, key: Any) -> bool:
        if isinstance(items, Mapping):
            return key in items
        if _isList(items):
            return isinstance(key, int) and 0 <= key < len(items)
        return False

    @staticmethod
    def first(items: Any, callback: Callable[[Any, Any], bool] | None = None, default: Any = None) -> Any:
        pairs = items.items() if isinstance(items, Mapping) else enumerate(items or [])
        for key, value in pairs:
            if callback is None or callback(value, key):
                return value
        return _resolve(default)

    @staticmethod
    def last(items: Any, callback: Callable[[Any, Any], bool] | None = None, default: Any = None) -> Any:
        pairs = list(items.items() if isinstance(items, Mapping) else enumerate(items or []))
        for key, value in reversed(pairs):
            if callback is None or callback(value, key):
                return value
        return _resolve(default)

    @staticmethod
    def take(items: list, limit: int) -> list:
        return list(items)[:limit] if limit >= 0 else list(items)[limit:]

    @staticmethod
    def flatten(items: Any, depth: float = float("inf")) -> list:
        flat: list = []
        values = items.values() if isinstance(items, Mapping) else items
        for item in values:
            if isinstance(item, Mapping) or _isList(item):
                if depth <= 1:
                    flat.extend(item.values() if isinstance(item, Mapping) else item)
                else:
                    flat.extend(Arr.flatten(item, depth - 1))
            else:
                flat.append(item)
        return flat

    @staticmethod
    def forget(items: Any, keys: Any) -> None:
        for key in ([keys] if isinstance(keys, (str, int)) else list(keys)):
            if isinstance(items, Mapping) and key in items:
                del items[key]
                continue
            data_forget(items, key)

    @staticmethod
    def get(items: Any, key: Any = None, default: Any = None) -> Any:
        if key is None:
            return items
        if isinstance(items, Mapping) and key in items:
            return items[key]
        return data_get(items, key, default)

    @staticmethod
    def has(items: Any, keys: Any) -> bool:
        wanted = [keys] if isinstance(keys, (str, int)) else list(keys)
        if not wanted:
            return False
        return all(data_get(items, key, _MISSING) is not _MISSING for key in wanted)

    @staticmethod
    def hasAny(items: Any, keys: Any) -> bool:
        wanted = [keys] if isinstance(keys, (str, int)) else list(keys)
        return any(Arr.has(items, key) for key in wanted)

    @staticmethod
    def hasAll(items: Any, keys: Any) -> bool:
        return Arr.has(items, keys)

    @staticmethod
    def isAssoc(items: Any) -> bool:
        return isinstance(items, Mapping)

    @staticmethod
    def isList(items: Any) -> bool:
        return _isList(items)

    @staticmethod
    def join(items: Iterable[Any], glue: str, finalGlue: str = "") -> str:
        values = [str(item) for item in items]
        if finalGlue == "" or len(values) < 2:
            return glue.join(values)
        return glue.join(values[:-1]) + finalGlue + values[-1]

    @staticmethod
    def keyBy(items: Iterable[Any], key: Any) -> dict:
        keyed: dict = {}
        for item in items:
            keyed[key(item) if callable(key) else data_get(item, key)] = item
        return keyed

    @staticmethod
    def prependKeysWith(items: Mapping, prefix: str) -> dict:
        return {f"{prefix}{key}": value for key, value in items.items()}

    @staticmethod
    def only(items: Mapping, keys: Any) -> dict:
        wanted = [keys] if isinstance(keys, (str, int)) else list(keys)
        return {key: items[key] for key in wanted if key in items}

    @staticmethod
    def select(items: Iterable[Mapping], keys: Any) -> list[dict]:
        return [Arr.only(item, keys) for item in items]

    @staticmethod
    def pluck(items: Iterable[Any], value: Any, key: Any = None) -> list | dict:
        values = items.values() if isinstance(items, Mapping) else items
        if key is None:
            return [data_get(item, value) for item in values]
        return {data_get(item, key): data_get(item, value) for item in values}

    @staticmethod
    def map(items: Any, callback: Callable[[Any, Any], Any]) -> Any:
        if isinstance(items, Mapping):
            return {key: callback(value, key) for key, value in items.items()}
        return [callback(value, index) for index, value in enumerate(items)]

    @staticmethod
    def mapWithKeys(items: Any, callback: Callable[[Any, Any], Mapping]) -> dict:
        result: dict = {}
        pairs = items.items() if isinstance(items, Mapping) else enumerate(items)
        for key, value in pairs:
            result.update(callback(value, key))
        return result

    @staticmethod
    def mapSpread(items: Iterable[Iterable[Any]], callback: Callable[..., Any]) -> list:
        return [callback(*item) for item in items]

    @staticmethod
    def prepend(items: Any, value: Any, key: Any = _MISSING) -> Any:
        if key is _MISSING:
            return [value, *items]
        return {key: value, **items}

    @staticmethod
    def pull(items: Any, key: Any, default: Any = None) -> Any:
        value = Arr.get(items, key, default)
        Arr.forget(items, key)
        return value

    @staticmethod
    def query(items: Mapping) -> str:
        return urlencode(Arr.dot(items), doseq=True)

    @staticmethod
    def random(items: Any, number: int | None = None, preserveKeys: bool = False) -> Any:
        values = list(items.values()) if isinstance(items, Mapping) else list(items)
        if number is None:
            if not values:
                raise ValueError("You requested 1 item, but there are 0 items available.")
            return randomModule.choice(values)
        if number > len(values):
            raise ValueError(f"You requested {number} items, but there are only {len(values)} items available.")
        if preserveKeys and isinstance(items, Mapping):
            keys = randomModule.sample(list(items.keys()), number)
            return {key: items[key] for key in keys}
        return randomModule.sample(values, number)

    @staticmethod
    def set(items: Any, key: Any, value: Any) -> Any:
        if key is None:
            return value
        return data_set(items, key, value)

    @staticmethod
    def shuffle(items: Iterable[Any], seed: int | None = None) -> list:
        values = list(items)
        randomModule.Random(seed).shuffle(values) if seed is not None else randomModule.shuffle(values)
        return values

    @staticmethod
    def sort(items: Any, callback: Any = None) -> Any:
        keyFunction = None
        if callable(callback):
            keyFunction = callback
        elif isinstance(callback, str):
            keyFunction = lambda item: data_get(item, callback)  # noqa: E731
        if isinstance(items, Mapping):
            return dict(sorted(items.items(), key=(lambda pair: keyFunction(pair[1])) if keyFunction else (lambda pair: pair[1])))
        return sorted(items, key=keyFunction)

    @staticmethod
    def sortDesc(items: Any, callback: Any = None) -> Any:
        ordered = Arr.sort(items, callback)
        return dict(reversed(list(ordered.items()))) if isinstance(ordered, dict) else list(reversed(ordered))

    @staticmethod
    def sortRecursive(items: Any, descending: bool = False) -> Any:
        if isinstance(items, Mapping):
            return {key: Arr.sortRecursive(items[key], descending) for key in sorted(items, reverse=descending)}
        if _isList(items):
            values = [Arr.sortRecursive(item, descending) for item in items]
            try:
                return sorted(values, reverse=descending)
            except TypeError:
                return values
        return items

    @staticmethod
    def sortRecursiveDesc(items: Any) -> Any:
        return Arr.sortRecursive(items, True)

    @staticmethod
    def toCssClasses(items: Any) -> str:
        classes = []
        pairs = items.items() if isinstance(items, Mapping) else [(value, True) for value in items]
        for name, condition in pairs:
            if condition:
                classes.append(str(name))
        return " ".join(classes)

    @staticmethod
    def toCssStyles(items: Any) -> str:
        styles = []
        pairs = items.items() if isinstance(items, Mapping) else [(value, True) for value in items]
        for style, condition in pairs:
            if condition:
                styles.append(str(style).rstrip(";") + ";")
        return " ".join(styles)

    @staticmethod
    def where(items: Any, callback: Callable[[Any, Any], bool]) -> Any:
        if isinstance(items, Mapping):
            return {key: value for key, value in items.items() if callback(value, key)}
        return [value for index, value in enumerate(items) if callback(value, index)]

    @staticmethod
    def reject(items: Any, callback: Callable[[Any, Any], bool]) -> Any:
        return Arr.where(items, lambda value, key: not callback(value, key))

    @staticmethod
    def whereNotNull(items: Any) -> Any:
        return Arr.where(items, lambda value, _key: value is not None)

    @staticmethod
    def wrap(value: Any) -> list:
        if value is None:
            return []
        return list(value) if _isList(value) else [value]

    @staticmethod
    def partition(items: Iterable[Any], callback: Callable[[Any, Any], bool]) -> tuple[list, list]:
        passed, failed = [], []
        for index, value in enumerate(items):
            (passed if callback(value, index) else failed).append(value)
        return passed, failed

    @staticmethod
    def every(items: Iterable[Any], callback: Callable[[Any, Any], bool]) -> bool:
        return all(callback(value, index) for index, value in enumerate(items))

    @staticmethod
    def some(items: Iterable[Any], callback: Callable[[Any, Any], bool]) -> bool:
        return any(callback(value, index) for index, value in enumerate(items))

    @staticmethod
    def string(items: Any, key: Any, default: Any = None) -> str:
        value = Arr.get(items, key, default)
        if not isinstance(value, str):
            raise TypeError(f"Array value for key [{key}] must be a string, {type(value).__name__} found.")
        return value

    @staticmethod
    def integer(items: Any, key: Any, default: Any = None) -> int:
        value = Arr.get(items, key, default)
        if not isinstance(value, int) or isinstance(value, bool):
            raise TypeError(f"Array value for key [{key}] must be an integer, {type(value).__name__} found.")
        return value

    @staticmethod
    def float(items: Any, key: Any, default: Any = None) -> float:
        value = Arr.get(items, key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise TypeError(f"Array value for key [{key}] must be a float, {type(value).__name__} found.")
        return float(value)

    @staticmethod
    def boolean(items: Any, key: Any, default: Any = None) -> bool:
        value = Arr.get(items, key, default)
        if not isinstance(value, bool):
            raise TypeError(f"Array value for key [{key}] must be a boolean, {type(value).__name__} found.")
        return value

    @staticmethod
    def array(items: Any, key: Any, default: Any = None) -> Any:
        value = Arr.get(items, key, default)
        if not isinstance(value, (Mapping, list, tuple)):
            raise TypeError(f"Array value for key [{key}] must be an array, {type(value).__name__} found.")
        return value


def collect(items: Any = None) -> Any:
    from piravel.support.collection import Collection

    return Collection(items if items is not None else [])


__all__ = ["Arr", "collect", "data_fill", "data_forget", "data_get", "data_set", "head", "last"]

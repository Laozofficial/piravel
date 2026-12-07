"""Visibility markers.

Python has no access modifiers. `@public`, `@protected` and `@private` are
readable markers so a Piravel class reads like a Laravel class. They are
documentation only: nothing is enforced, by design. The `_name` convention does
the real work of saying "do not call this from outside".
"""

from typing import Callable, TypeVar

F = TypeVar("F", bound=Callable)


def public(fn: F) -> F:
    fn.__visibility__ = "public"  # type: ignore[attr-defined]
    return fn


def protected(fn: F) -> F:
    fn.__visibility__ = "protected"  # type: ignore[attr-defined]
    return fn


def private(fn: F) -> F:
    fn.__visibility__ = "private"  # type: ignore[attr-defined]
    return fn

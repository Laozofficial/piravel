"""The type of the logged-in user, for editors and type checkers only.

When the app has typed models (`venom model:types` writes them to .venom/types, which
pyproject's [tool.pyright] stubPath points at), `CurrentUser` is the app's own User model, so
`auth().user().email` autocompletes and is checked. Without them it is `AuthenticatableUser`:
any object with getAuthIdentifier(), whose other attributes are allowed and typed Any.

Nothing here changes what runs; at run time every name below is the Protocol.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol


class AuthenticatableUser(Protocol):
    """What every user object offers: its identifier, and attributes read from its record."""

    def getAuthIdentifier(this) -> Any: ...

    def getAuthIdentifierName(this) -> str: ...

    def __getattr__(this, name: str) -> Any: ...


if TYPE_CHECKING:
    try:
        from app.Models.User import User as CurrentUser  # type: ignore[import-not-found, import-untyped]
    except ImportError:
        CurrentUser = AuthenticatableUser  # type: ignore[misc, assignment]
else:
    CurrentUser = AuthenticatableUser


class TypedAuthScope(Protocol):
    """What auth() and ctx.Auth look like to a type checker: user() is the app's User."""

    def user(this) -> CurrentUser | None: ...

    def check(this) -> bool: ...

    def guest(this) -> bool: ...

    def id(this) -> Any: ...

    def guard(this, name: str | None = None) -> TypedAuthScope: ...

    def __getattr__(this, name: str) -> Any: ...


__all__ = ["AuthenticatableUser", "CurrentUser", "TypedAuthScope"]

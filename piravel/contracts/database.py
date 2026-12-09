"""What the framework asks of a database package. Any ORM can stand behind these.

A bridge (a service provider listed in bootstrap/providers.py) registers its implementations
with piravel.database.Database and piravel.http.exceptions.NotFound. SnakeORM's bridge is
snakeorm.piravel.DatabaseServiceProvider. These are Protocols: nothing has to inherit them.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable, Protocol, runtime_checkable


@runtime_checkable
class QueryBuilder(Protocol):
    """The slice of Laravel's query builder that framework services use on their own tables
    (cache, sessions, jobs, failed_jobs, notifications, password_reset_tokens) and that the
    exists and unique rules use. Each method returns the builder unless it says otherwise."""

    def where(this, column: Any, operator: Any = None, value: Any = None) -> "QueryBuilder": ...
    def whereIn(this, column: str, values: Iterable[Any]) -> "QueryBuilder": ...
    def whereNull(this, column: str) -> "QueryBuilder": ...
    def orderBy(this, column: str, direction: str = "asc") -> "QueryBuilder": ...
    def limit(this, value: int) -> "QueryBuilder": ...
    def first(this, *columns: Any) -> Any: ...
    def get(this, *columns: Any) -> Iterable[Any]: ...
    def count(this, column: str = "*") -> int: ...
    def exists(this) -> bool: ...
    def insert(this, values: dict | list[dict]) -> Any: ...
    def update(this, values: dict) -> int: ...
    def delete(this) -> int: ...
    def increment(this, column: str, amount: int = 1) -> int: ...


@runtime_checkable
class Connection(Protocol):
    """One database connection: DB.connection(name) in Laravel."""

    def table(this, name: str) -> QueryBuilder: ...
    def transaction(this, callback: Callable[..., Any]) -> Any: ...


class ConnectionResolver(Protocol):
    """Gives the named connection, or the default one for None."""

    def __call__(this, name: str | None = None) -> Connection: ...


class DatabaseRefresher(Protocol):
    """What RefreshDatabase needs: a throwaway database, migrated, and optionally seeded."""

    def refresh(this, app: Any, seed: bool) -> None:
        """Called after the app booted: drop every table, run every migration, seed if asked."""


class RouteBindable(Protocol):
    """A class route model binding understands: `def show(this, post: Post)` for /posts/{post}.
    Return None when nothing matches and the framework answers 404."""

    @classmethod
    def resolveRouteBinding(cls, value: Any, field: str | None = None) -> Any: ...

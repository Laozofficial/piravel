"""Where framework services find the application's database, whichever package provides it.

Piravel has no ORM of its own. A database package's bridge registers a connection resolver
and, optionally, a refresher for tests:

    Database.resolveConnectionsUsing(lambda name=None: DB.connection(name))
    Database.refreshUsing(SnakeOrmRefresher())

SnakeORM's bridge, snakeorm.piravel.DatabaseServiceProvider, does both. The contracts are in
piravel.contracts.database.
"""

from __future__ import annotations

from typing import Any

from piravel.contracts.database import Connection, ConnectionResolver, DatabaseRefresher


class NoDatabaseConfigured(RuntimeError):
    """A framework service needed a database and no database package was registered."""


class Database:
    _resolver: ConnectionResolver | None = None
    _refresher: DatabaseRefresher | None = None

    @classmethod
    def resolveConnectionsUsing(cls, resolver: ConnectionResolver | None) -> None:
        cls._resolver = resolver

    @classmethod
    def refreshUsing(cls, refresher: DatabaseRefresher | None) -> None:
        cls._refresher = refresher

    @classmethod
    def hasConnections(cls) -> bool:
        return cls._resolver is not None

    @classmethod
    def connection(cls, name: str | None = None, needed: str = "This feature") -> Connection:
        if cls._resolver is None:
            raise NoDatabaseConfigured(
                f"{needed} stores its rows in a database, and no database package is registered. "
                f"Add a database bridge to bootstrap/providers.py, for SnakeORM "
                f"'snakeorm.piravel.DatabaseServiceProvider' (pip install \"piravel[snakeorm]\"), "
                f"or pick a driver that needs no database, such as file, array or redis. "
                f"(Your own raw SQL needs no package: from piravel import DB; DB.select(...).)")
        return cls._resolver(name)

    @classmethod
    def refresher(cls) -> DatabaseRefresher:
        if cls._refresher is None:
            raise NoDatabaseConfigured(
                "RefreshDatabase needs a database package that knows how to migrate a throwaway "
                "database. List 'snakeorm.piravel.DatabaseServiceProvider' in bootstrap/providers.py, "
                "or register your own with Database.refreshUsing().")
        return cls._refresher

    @classmethod
    def reset(cls) -> None:
        cls._resolver = None
        cls._refresher = None


def connectionResolver(needed: str) -> Any:
    """A lazy resolver for a service that is configured at boot but connects later, so the
    bridge only has to be registered by the time the first query runs."""
    return lambda name=None: Database.connection(name, needed)


__all__ = ["Database", "NoDatabaseConfigured", "connectionResolver"]

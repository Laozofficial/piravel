"""config:cache, route:cache, event:cache and optimize, with their :clear partners, as Artisan has them.

The caches live in bootstrap/cache. While one exists the application reads it instead of the
files it was built from, so run `venom optimize:clear` (or the single :clear) after changing
config, routes or listeners.
"""

from __future__ import annotations

from pathlib import Path

from venom.console import Command
from venom.support.project import projectApplication


def _remove(path: Path) -> bool:
    if path.is_file():
        path.unlink()
        return True
    return False


class ConfigCacheCommand(Command):
    signature = "config:cache"
    description = "Create a cache file for faster configuration loading"

    def handle(this) -> int:
        from venom.foundation.caching import CacheError, writeConfigCache
        from venom.support.config import config

        application = projectApplication(fresh=True)
        _remove(application.getCachedConfigPath())
        application.boot()
        try:
            writeConfigCache(application.getCachedConfigPath(), config())
        except CacheError as error:
            this.error(str(error))
            return 1
        this.info("Configuration cached successfully.")
        return 0


class ConfigClearCommand(Command):
    signature = "config:clear"
    description = "Remove the configuration cache file"

    def handle(this) -> int:
        _remove(projectApplication().getCachedConfigPath())
        this.info("Configuration cache cleared successfully.")
        return 0


class RouteCacheCommand(Command):
    signature = "route:cache"
    description = "Create a route cache file for faster route registration"

    def handle(this) -> int:
        import json

        from venom.foundation.caching import CacheError, serializeRoutes
        from venom.routing import Route

        application = projectApplication(fresh=True)
        _remove(application.getCachedRoutesPath())
        application.boot()
        try:
            data = serializeRoutes(Route.router.routes, Route.router.fallbackAction)
        except CacheError as error:
            this.error(str(error))
            return 1
        target = application.getCachedRoutesPath()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=2), encoding="utf-8")
        this.info("Routes cached successfully.")
        return 0


class RouteClearCommand(Command):
    signature = "route:clear"
    description = "Remove the route cache file"

    def handle(this) -> int:
        _remove(projectApplication().getCachedRoutesPath())
        this.info("Route cache cleared successfully.")
        return 0


class EventCacheCommand(Command):
    signature = "event:cache"
    description = "Discover and cache the application's events and listeners"

    def handle(this) -> int:
        import json

        from venom.foundation.caching import discoveredListeners

        application = projectApplication(fresh=True)
        _remove(application.getCachedEventsPath())
        application.boot()
        found = discoveredListeners(application.pathFor("listeners"), application.moduleFor("listeners"))
        target = application.getCachedEventsPath()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(found, indent=2), encoding="utf-8")
        this.info("Events cached successfully.")
        return 0


class EventClearCommand(Command):
    signature = "event:clear"
    description = "Clear all cached events and listeners"

    def handle(this) -> int:
        _remove(projectApplication().getCachedEventsPath())
        this.info("Cached events cleared successfully.")
        return 0


class OptimizeCommand(Command):
    signature = "optimize"
    description = "Cache config, events, routes and views"

    steps = [("config", ConfigCacheCommand), ("events", EventCacheCommand), ("routes", RouteCacheCommand)]

    def handle(this) -> int:
        from venom.console.commands.view import ViewCacheCommand

        this.info("Caching framework bootstrap, configuration, and metadata.")
        for label, commandClass in [*this.steps, ("views", ViewCacheCommand)]:
            code = commandClass(this.app, this.output).run([])
            if code != 0:
                this.error(f"Caching {label} failed.")
                return code
        return 0


class OptimizeClearCommand(Command):
    signature = "optimize:clear"
    description = "Remove the cached bootstrap files"

    def handle(this) -> int:
        from venom.console.commands.cache import CacheClearCommand
        from venom.console.commands.view import ViewClearCommand

        this.info("Clearing cached bootstrap files.")
        for commandClass in (CacheClearCommand, ConfigClearCommand, EventClearCommand, RouteClearCommand, ViewClearCommand):
            code = commandClass(this.app, this.output).run([])
            if code != 0:
                return code
        return 0

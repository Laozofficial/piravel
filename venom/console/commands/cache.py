"""Cache console commands: cache:clear, cache:forget, cache:table."""

from __future__ import annotations

from venom.console import Command
from venom.console.commands.auth import ProjectCommand
from venom.console.commands.orm import RequiresVenomorm
from venom.support.project import bootApplication


class CacheClearCommand(Command):
    signature = "cache:clear {store? : The name of the store you would like to clear} {--tags= : Comma separated tags to flush}"
    description = "Flush the application cache"

    def handle(this) -> int:
        from venom.cache import Cache

        bootApplication()
        store = Cache.store(this.argument("store") or None)
        tags = this.option("tags")
        if tags:
            store.tags([tag.strip() for tag in tags.split(",") if tag.strip()]).flush()
        else:
            store.flush()
        this.info("Application cache cleared successfully.")
        return 0


class CacheForgetCommand(Command):
    signature = "cache:forget {key : The key to remove} {store? : The store to remove the key from}"
    description = "Remove an item from the cache"

    def handle(this) -> int:
        from venom.cache import Cache

        bootApplication()
        Cache.store(this.argument("store") or None).forget(this.argument("key"))
        this.info(f"The [{this.argument('key')}] key has been removed from the cache.")
        return 0


class CacheTableCommand(RequiresVenomorm, ProjectCommand):
    signature = "cache:table"
    description = "Create a migration for the cache database table"

    def handle(this) -> int:
        this.writeMigration("create_cache_table", "create_cache_table.stub")
        return 0

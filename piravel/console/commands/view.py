"""view:clear and view:cache, as Artisan has them."""

from __future__ import annotations

from piravel.console import Command
from piravel.support.project import bootApplication


class ViewClearCommand(Command):
    signature = "view:clear"
    description = "Clear all compiled view files"

    def handle(this) -> int:
        application = bootApplication()
        cache = application.storagePath("framework", "views")
        removed = 0
        if cache.is_dir():
            for file in cache.glob("*.py"):
                file.unlink()
                removed += 1
        from piravel.view import Blade

        Blade.flushCache()
        this.info(f"Compiled views cleared successfully. ({removed} files removed)")
        return 0


class ViewCacheCommand(Command):
    signature = "view:cache"
    description = "Compile all of the application's Blade templates"

    def handle(this) -> int:
        application = bootApplication()
        from piravel.view import Blade

        cache = application.storagePath("framework", "views")
        cache.mkdir(parents=True, exist_ok=True)
        Blade.cachePath = cache
        compiled = 0
        for base in Blade.paths:
            for file in sorted(base.rglob("*.blade.html")):
                name = file.relative_to(base).as_posix()[: -len(".blade.html")].replace("/", ".")
                Blade.compiled(name)
                compiled += 1
        this.info(f"Blade templates cached successfully. ({compiled} views)")
        return 0

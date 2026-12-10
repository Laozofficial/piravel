import platform
import sys

from venom import __version__
from venom.console import Command


class AboutCommand(Command):
    signature = "about {--only= : The section to display (environment, cache, drivers)}"
    description = "Display basic information about your application"

    def handle(this) -> None:
        import venom_console

        only = str(this.option("only") or "").lower()
        if not only:
            this.table(
                ["Component", "Version"],
                [
                    ["Venom", __version__],
                    ["venom-console", venom_console.__version__],
                    ["Python", platform.python_version()],
                    ["Platform", f"{platform.system()} {platform.release()}"],
                    ["Executable", sys.executable],
                ],
            )
        application = _projectApplication()
        if application is None:
            return
        for title, rows in _sections(application):
            if only and only != title.lower():
                continue
            this.newLine()
            this.table([title, ""], rows)


def _projectApplication():
    """The booted project, or None when `about` runs outside one (it still shows versions then)."""
    from venom.console.project import projectRoot

    if projectRoot() is None:
        return None
    try:
        from venom.support.project import bootApplication

        return bootApplication()
    except Exception:  # noqa: BLE001  (a broken project still gets the version table)
        return None


def _sections(application) -> list[tuple[str, list[list[str]]]]:
    from venom.support.config import config

    def cached(flag: bool) -> str:
        return "CACHED" if flag else "NOT CACHED"

    compiledViews = application.storagePath("framework", "views")
    viewsCached = compiledViews.is_dir() and any(compiledViews.glob("*.py"))
    return [
        ("Environment", [
            ["Application Name", str(config("app.name") or "")],
            ["Environment", str(config("app.env") or "")],
            ["Debug Mode", "ENABLED" if config("app.debug") else "OFF"],
            ["URL", str(config("app.url") or "")],
            ["Maintenance Mode", "ENABLED" if application.isDownForMaintenance() else "OFF"],
            ["Timezone", str(config("app.timezone") or "UTC")],
            ["Locale", str(config("app.locale") or "en")],
        ]),
        ("Cache", [
            ["Config", cached(application.configurationIsCached())],
            ["Events", cached(application.eventsAreCached())],
            ["Routes", cached(application.routesAreCached())],
            ["Views", cached(viewsCached)],
        ]),
        ("Drivers", [
            ["Cache", str(config("cache.default") or "file")],
            ["Database", str(config("database.default") or "none")],
            ["Logs", str(config("logging.default") or "stack")],
            ["Mail", str(config("mail.default") or "log")],
            ["Queue", str(config("queue.default") or "sync")],
            ["Session", str(config("session.driver") or "file")],
        ]),
    ]

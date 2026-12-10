"""Where is the application? Walk up from the working directory until a Venom
project is found. VENOM_BASE_PATH overrides the search."""

from __future__ import annotations

import os
from pathlib import Path


class NotAProject(Exception):
    pass


def basePath(start: str | os.PathLike | None = None) -> Path:
    override = os.environ.get("VENOM_BASE_PATH")
    if override:
        return Path(override).resolve()
    here = Path(start or os.getcwd()).resolve()
    for folder in [here, *here.parents]:
        if (folder / "routes").is_dir() and (folder / "app").is_dir():
            return folder
    raise NotAProject(
        f"{here} is not inside a Venom project (no app/ and routes/ folders found).\n"
        "Run `venom new <name>` to create one, then `cd` into it."
    )


def projectApplication(start: str | os.PathLike | None = None, fresh: bool = False):
    """The project's Application, not booted yet. bootstrap/app.py builds it when the project has
    one, so the server, commands and tests all get the same middleware, providers and settings.
    fresh=True runs bootstrap/app.py again for a brand-new Application, as every test needs: a
    booted app keeps the config (and database) it booted with."""
    import importlib
    import sys

    from venom.foundation.application import Application

    root = basePath(start)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    bootstrapFile = root / "bootstrap" / "app.py"
    if bootstrapFile.is_file():
        cached = sys.modules.get("bootstrap.app")
        cachedFile = getattr(cached, "__file__", None)
        if cached is not None and (fresh or cachedFile is None or Path(cachedFile).resolve() != bootstrapFile.resolve()):
            # Another project's bootstrap (one test run can see several projects): load this one
            for name in [name for name in sys.modules if name == "bootstrap" or name.startswith("bootstrap.")]:
                del sys.modules[name]
        bootstrap = importlib.import_module("bootstrap.app")
        application = getattr(bootstrap, "app", None)
        if isinstance(application, Application):
            return application
    return Application(root)


def bootApplication(start: str | os.PathLike | None = None):
    """The project's Application, booted: config loaded, database configured, routes registered.
    Uses bootstrap/app.py when the project has one so commands and the server share one object.
    Inside Artisan.call the running application is reused, so a command called from a request or
    a job sees the same config, database and fakes."""
    from venom.console.artisan import Artisan

    if Artisan.callDepth > 0:
        running = _runningApplication(start)
        if running is not None:
            return running
    return projectApplication(start).boot()


def _runningApplication(start: str | os.PathLike | None):
    from venom.foundation.application import Application

    try:
        current = Application.current()
    except RuntimeError:
        return None
    return current if current.booted and current.basePath == basePath(start) else None

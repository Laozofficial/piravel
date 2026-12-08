"""Where is the application? Walk up from the working directory until a Piravel
project is found. PIRAVEL_BASE_PATH overrides the search."""

from __future__ import annotations

import os
from pathlib import Path


class NotAProject(Exception):
    pass


def basePath(start: str | os.PathLike | None = None) -> Path:
    override = os.environ.get("PIRAVEL_BASE_PATH")
    if override:
        return Path(override).resolve()
    here = Path(start or os.getcwd()).resolve()
    for folder in [here, *here.parents]:
        if (folder / "routes").is_dir() and (folder / "app").is_dir():
            return folder
    raise NotAProject(
        f"{here} is not inside a Piravel project (no app/ and routes/ folders found).\n"
        "Run `piravel new <name>` to create one, then `cd` into it."
    )


def bootApplication(start: str | os.PathLike | None = None):
    """The project's Application, booted: config loaded, database configured, routes registered.
    Uses bootstrap/app.py when the project has one so commands and the server share one object."""
    import importlib
    import sys

    from piravel.foundation.application import Application

    root = basePath(start)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    if (root / "bootstrap" / "app.py").is_file():
        bootstrap = importlib.import_module("bootstrap.app")
        application = getattr(bootstrap, "app", None)
        if isinstance(application, Application):
            return application.boot()
    return Application(root).boot()

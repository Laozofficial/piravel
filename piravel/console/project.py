"""The commands a project defines itself, registered with the console when it starts inside one:

* closure commands from routes/console.py (`Artisan.command(...)`)
* Command subclasses in app/Console/Commands

piravel-console calls `registerProjectCommands` through the `piravel.command_providers` entry point.
"""

from __future__ import annotations

import importlib
import inspect
import runpy
import sys
from pathlib import Path
from typing import Any


def projectRoot() -> Path | None:
    """The project around the current directory, or None when the console runs outside one."""
    from piravel.support.project import basePath

    try:
        root = basePath()
    except Exception:  # noqa: BLE001
        return None
    if (root / "routes").is_dir() or (root / "config").is_dir():
        return root
    return None


def registerProjectCommands(console: Any) -> None:
    root = projectRoot()
    if root is None:
        return
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    for commandClass in closureCommands(root) + classCommands(root):
        console.add(commandClass)


def closureCommands(root: Path) -> list[type]:
    from piravel.console.artisan import Artisan
    from piravel.console.scheduling import Schedule

    consoleRoutes = root / "routes" / "console.py"
    if not consoleRoutes.is_file():
        return []
    Artisan.reset()
    Schedule.clear()
    runpy.run_path(str(consoleRoutes), run_name="routes.console")
    return list(Artisan.closures)


def classCommands(root: Path) -> list[type]:
    from piravel.console import Command

    folder = root / "app" / "Console" / "Commands"
    if not folder.is_dir():
        return []
    found: list[type] = []
    for file in sorted(folder.glob("*.py")):
        if file.name.startswith("_"):
            continue
        module = importlib.import_module(f"app.Console.Commands.{file.stem}")
        for _name, candidate in inspect.getmembers(module, inspect.isclass):
            if issubclass(candidate, Command) and candidate is not Command and candidate.__module__ == module.__name__ and getattr(candidate, "signature", ""):
                found.append(candidate)
    return found

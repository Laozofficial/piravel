"""The commands a project defines itself, registered with the console when it starts inside one:

* closure commands from routes/console.py (`Artisan.command(...)`)
* Command subclasses in app/Console/Commands

It also adds the framework commands listed in venom.console.commands.registry, which have no
entry point of their own yet.

venom-console calls `registerProjectCommands` through the `venom.command_providers` entry point.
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
    from venom.support.project import basePath

    try:
        root = basePath()
    except Exception:  # noqa: BLE001
        return None
    if (root / "routes").is_dir() or (root / "config").is_dir():
        return root
    return None


def registerProjectCommands(console: Any) -> None:
    from venom.console.commands.registry import registerFrameworkCommands

    registerFrameworkCommands(console)
    root = projectRoot()
    if root is None:
        return
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    for commandClass in closureCommands(root) + classCommands(root):
        console.add(commandClass)


def closureCommands(root: Path) -> list[type]:
    from venom.console.artisan import Artisan
    from venom.console.scheduling import Schedule

    consoleRoutes = root / "routes" / "console.py"
    if not consoleRoutes.is_file():
        return []
    Artisan.reset()
    Schedule.clear()
    runpy.run_path(str(consoleRoutes), run_name="routes.console")
    return list(Artisan.closures)


def classCommands(root: Path) -> list[type]:
    from venom.console import Command

    from venom.support.paths import moduleFor, pathFor

    folder = pathFor("commands", root=root)
    package = moduleFor("commands", root=root)
    if not folder.is_dir():
        return []
    found: list[type] = []
    for file in sorted(folder.glob("*.py")):
        if file.name.startswith("_"):
            continue
        module = importlib.import_module(f"{package}.{file.stem}")
        for _name, candidate in inspect.getmembers(module, inspect.isclass):
            if issubclass(candidate, Command) and candidate is not Command and candidate.__module__ == module.__name__ and getattr(candidate, "signature", ""):
                found.append(candidate)
    return found

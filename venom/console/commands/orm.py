"""Generators that write ORM code: make:model, make:migration, make:seeder, make:factory and the
commands that write table migrations (session:table, cache:table, queue:table, make:auth, ...).

They write VenomORM code, so they run only in a project that uses VenomORM: venomorm installed and
its provider not turned off with dontDiscover. Anywhere else they stop and say why, instead of
writing files the app's own ORM cannot read. Generators for other ORMs come later.
"""

from __future__ import annotations

import importlib.util
import runpy
from pathlib import Path

VENOMORM_PROVIDER = "venomorm.venom.DatabaseServiceProvider"


def venomormProblem(projectRoot: Path | None) -> str | None:
    """Why this project cannot use the VenomORM generators, or None when it can."""
    if importlib.util.find_spec("venomorm") is None:
        return ("This command writes VenomORM code, and VenomORM is not installed. "
                "Install it with: pip install \"venom-framework[venomorm]\"")
    if projectRoot is None:
        return None
    listing = projectRoot / "bootstrap" / "providers.py"
    if not listing.is_file():
        return None
    try:
        namespace = runpy.run_path(str(listing), run_name="bootstrap.providers")
    except Exception:  # noqa: BLE001  (a broken providers file is the app's error to report, not ours)
        return None
    skipped = set(namespace.get("dontDiscover", []) or [])
    listed = set(namespace.get("providers", []) or [])
    turnedOff = skipped & {"*", "venomorm", VENOMORM_PROVIDER, "venomorm.venom:DatabaseServiceProvider"}
    if turnedOff and VENOMORM_PROVIDER not in listed:
        return ("This command writes VenomORM code, and this app has turned VenomORM off "
                "(dontDiscover in bootstrap/providers.py). Generators for other ORMs are not built yet; "
                "write the file by hand, or remove 'venomorm' from dontDiscover.")
    return None


class RequiresVenomorm:
    """Mixed into a command (before Command) so it refuses to run without VenomORM."""

    def run(this, argv: list[str]) -> int:
        from venom.support.project import NotAProject, basePath

        try:
            root = basePath()
        except NotAProject:
            root = None  # the command reports a missing project itself
        problem = venomormProblem(root)
        if problem is not None:
            this.fail(problem)
        return super().run(argv)


__all__ = ["RequiresVenomorm", "VENOMORM_PROVIDER", "venomormProblem"]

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

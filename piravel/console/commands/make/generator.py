"""Base for every make: command. Subclasses name a stub and a destination folder."""

from __future__ import annotations

import re
from pathlib import Path

from piravel.console import Command
from piravel.support.project import NotAProject, basePath

STUBS = Path(__file__).resolve().parent.parent.parent / "stubs"


class GeneratorCommand(Command):
    stub: str = ""
    type: str = "Class"
    folder: tuple[str, ...] = ()
    suffix: str = ""

    def root(this) -> Path:
        try:
            return basePath()
        except NotAProject as e:
            this.fail(str(e))
            raise

    def qualifyClass(this, name: str) -> str:
        name = name.strip().replace("/", "\\").split("\\")[-1]
        name = re.sub(r"\.py$", "", name)
        if this.suffix and not name.endswith(this.suffix):
            name += this.suffix
        if not re.match(r"^[A-Za-z_]\w*$", name):
            this.fail(f"\"{name}\" is not a valid class name.")
        return name

    def destination(this, className: str) -> Path:
        return this.root().joinpath(*this.folder) / f"{className}.py"

    def render(this, stub: str, replacements: dict[str, str]) -> str:
        source = (STUBS / stub).read_text(encoding="utf-8")
        for key, value in replacements.items():
            source = re.sub(r"\{\{\s*" + re.escape(key) + r"\s*\}\}", value, source)
        return source

    def writeClass(this, className: str, stub: str, replacements: dict[str, str]) -> Path | None:
        path = this.destination(className)
        if path.exists() and not this.option("force"):
            this.error(f"{this.type} already exists: {path.relative_to(this.root())}")
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        this._ensurePackage(path.parent)
        path.write_text(this.render(stub, {"class": className, **replacements}), encoding="utf-8", newline="\n")
        this._export(path.parent, className)
        this.info(f"{this.type} [{path.relative_to(this.root()).as_posix()}] created successfully.")
        return path

    def _ensurePackage(this, folder: Path) -> None:
        root = this.root()
        current = folder
        while current != root and root in current.parents:
            init = current / "__init__.py"
            if not init.exists():
                init.write_text("", encoding="utf-8")
            current = current.parent

    def _export(this, folder: Path, className: str) -> None:
        """Re-export the class from the package so `from app.models import Post` works."""
        init = folder / "__init__.py"
        line = f"from .{className} import {className}\n"
        existing = init.read_text(encoding="utf-8") if init.exists() else ""
        if line not in existing:
            init.write_text(existing + line, encoding="utf-8")


def snake(name: str) -> str:
    spaced = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", spaced).lower()


def studly(name: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[_\-\s]+", name) if part)


def plural(word: str) -> str:
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    if re.search(r"(s|x|z|ch|sh)$", word):
        return word + "es"
    return word + "s"

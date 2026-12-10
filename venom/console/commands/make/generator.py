"""Base for every make: command. Subclasses name a stub and a destination folder."""

from __future__ import annotations

import re
from pathlib import Path

from venom.console import Command
from venom.support.project import NotAProject, basePath

STUBS = Path(__file__).resolve().parent.parent.parent / "stubs"


class GeneratorCommand(Command):
    stub: str = ""
    type: str = "Class"
    folder: tuple[str, ...] = ()
    suffix: str = ""
    # Re-export the new class from its package's __init__.py (models, controllers). Tests are not.
    exportClass: bool = True

    def root(this) -> Path:
        try:
            return basePath()
        except NotAProject as e:
            this.fail(str(e))
            raise

    def qualifyClass(this, name: str) -> str:
        """'Api/PostController' means the class PostController inside an Api subfolder, as in Laravel."""
        parts = [part for part in re.split(r"[/\\]", name.strip()) if part]
        if not parts:
            this.fail("A class name is required.")
        className = re.sub(r"\.py$", "", parts[-1])
        if this.suffix and not className.endswith(this.suffix):
            className += this.suffix
        for part in parts[:-1] + [className]:
            if not re.match(r"^[A-Za-z_]\w*$", part):
                this.fail(f"\"{part}\" is not a valid class or folder name.")
        this.subfolders = tuple(parts[:-1])
        return className

    def destination(this, className: str) -> Path:
        return this.root().joinpath(*this.folder, *getattr(this, "subfolders", ())) / f"{className}.py"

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
        if this.exportClass:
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
            # The first import goes below the package's docstring, with a blank line between them
            if existing.strip() and "import " not in existing:
                existing = existing.rstrip("\n") + "\n\n"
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

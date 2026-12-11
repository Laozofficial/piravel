"""Where a Venom app keeps each kind of class, and so where `venom make:*` writes it and where
Venom looks for it again.

Every kind has Laravel's folder by default. An app moves any of them in its pyproject.toml:

    [tool.venom.paths]
    models = "src/domain/models"
    policies = "src/auth/policies"
    migrations = "db/migrations"

Paths are relative to the project root. A kind whose classes Venom imports (models, policies,
seeders, ...) must be a folder Python can import, so every part of it is a valid identifier.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from venom.support.project import basePath

DEFAULT_PATHS: dict[str, str] = {
    "models": "app/Models",
    "controllers": "app/Http/Controllers",
    "middleware": "app/Http/Middleware",
    "requests": "app/Http/Requests",
    "resources": "app/Http/Resources",
    "policies": "app/Policies",
    "providers": "app/Providers",
    "observers": "app/Observers",
    "rules": "app/Rules",
    "casts": "app/Casts",
    "scopes": "app/Models/Scopes",
    "events": "app/Events",
    "listeners": "app/Listeners",
    "jobs": "app/Jobs",
    "mail": "app/Mail",
    "notifications": "app/Notifications",
    "commands": "app/Console/Commands",
    "channels": "app/Broadcasting",
    "exceptions": "app/Exceptions",
    "enums": "app/Enums",
    "interfaces": "app/Contracts",
    "traits": "app/Concerns",
    "classes": "app",
    "migrations": "database/migrations",
    "seeders": "database/seeders",
    "factories": "database/factories",
    "schema": "database/schema",
    "views": "resources/views",
    "tests": "tests",
}

# Kinds that follow another one when the app does not set them: scopes live next to the models.
FOLLOWS: dict[str, tuple[str, str]] = {"scopes": ("models", "Scopes")}

# Kinds Venom reads as files rather than importing them, so their folders may be any name.
FILE_KINDS = {"migrations", "schema", "views", "tests"}


class PathsError(ValueError):
    """A [tool.venom.paths] entry that cannot work: an unknown kind, or a folder outside the project."""


_cache: dict[Path, tuple[int, dict[str, str]]] = {}


def projectPaths(root: Path | None = None) -> dict[str, str]:
    """Every kind and its folder relative to the project root, as POSIX paths."""
    root = Path(root or basePath()).resolve()
    pyproject = root / "pyproject.toml"
    stamp = pyproject.stat().st_mtime_ns if pyproject.is_file() else -1
    cached = _cache.get(root)
    if cached is not None and cached[0] == stamp:
        return dict(cached[1])
    chosen = _readTable(pyproject) if stamp != -1 else {}
    paths = dict(DEFAULT_PATHS)
    for kind, folder in chosen.items():
        paths[kind] = folder
    for kind, (parentKind, subfolder) in FOLLOWS.items():
        if kind not in chosen and parentKind in chosen:
            paths[kind] = f"{paths[parentKind]}/{subfolder}"
    for kind, folder in paths.items():
        _validate(root, kind, folder)
    _cache[root] = (stamp, paths)
    return dict(paths)


def pathFor(kind: str, *parts: str, root: Path | None = None) -> Path:
    """The absolute folder of a kind, or a file inside it: pathFor('models', 'User.py')."""
    root = Path(root or basePath()).resolve()
    return root.joinpath(*_kindFolder(kind, root).split("/"), *parts)


def moduleFor(kind: str, *names: str, root: Path | None = None) -> str:
    """The dotted module of a kind, or of a class inside it: moduleFor('policies', 'PostPolicy')."""
    root = Path(root or basePath()).resolve()
    folder = _kindFolder(kind, root)
    parts = [part for part in folder.split("/") if part not in ("", ".")]
    return ".".join([*parts, *names])


def relativeFor(kind: str, root: Path | None = None) -> str:
    """The folder of a kind relative to the project root, as written in pyproject.toml."""
    return _kindFolder(kind, Path(root or basePath()).resolve())


def _kindFolder(kind: str, root: Path) -> str:
    paths = projectPaths(root)
    if kind not in paths:
        raise PathsError(f"Unknown kind of class [{kind}]. Known kinds: {', '.join(sorted(DEFAULT_PATHS))}.")
    return paths[kind]


def _readTable(pyproject: Path) -> dict[str, str]:
    try:
        document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as problem:
        raise PathsError(f"{pyproject} could not be read: {problem}") from problem
    table = document.get("tool", {}).get("venom", {}).get("paths", {})
    if not isinstance(table, dict):
        raise PathsError("[tool.venom.paths] in pyproject.toml must be a table of kind = \"folder\" entries.")
    chosen: dict[str, str] = {}
    for kind, folder in table.items():
        if kind not in DEFAULT_PATHS:
            raise PathsError(
                f"[tool.venom.paths] names an unknown kind [{kind}]. Known kinds: {', '.join(sorted(DEFAULT_PATHS))}.")
        if not isinstance(folder, str) or not folder.strip():
            raise PathsError(f"[tool.venom.paths] {kind} must be a folder, like \"{DEFAULT_PATHS[kind]}\".")
        chosen[kind] = folder.strip().replace("\\", "/").strip("/")
    return chosen


def _validate(root: Path, kind: str, folder: str) -> None:
    if Path(folder).is_absolute() or re.match(r"^[A-Za-z]:", folder):
        raise PathsError(f"[tool.venom.paths] {kind} = \"{folder}\" must be relative to the project root.")
    resolved = (root / folder).resolve()
    if resolved != root and root not in resolved.parents:
        raise PathsError(f"[tool.venom.paths] {kind} = \"{folder}\" is outside the project.")
    if kind in FILE_KINDS:
        return
    for part in folder.split("/"):
        if not part.isidentifier():
            raise PathsError(
                f"[tool.venom.paths] {kind} = \"{folder}\": Venom imports {kind} as Python modules, so every "
                f"folder name must be a valid identifier, and \"{part}\" is not. Use underscores instead of dashes.")


__all__ = ["DEFAULT_PATHS", "PathsError", "moduleFor", "pathFor", "projectPaths", "relativeFor"]

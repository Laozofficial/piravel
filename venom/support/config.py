"""`config('app.name')`: dotted access into the application's configuration.

Values come from the project's config/ folder: each config/<file>.py defines a
dict named `config`, reachable as config('<file>.<key>'), exactly like Laravel's
config/<file>.php returning an array. Sensible defaults cover a project with no
config folder at all.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from typing import Any

from venom.support.env import env

_store: dict[str, Any] = {}


def loadDefaults() -> None:
    _store.clear()
    _store.update({
        "app": {
            "name": env("APP_NAME", "Venom"),
            "env": env("APP_ENV", "production"),
            "debug": bool(env("APP_DEBUG", False)),
            "url": env("APP_URL", "http://localhost:8000"),
            "timezone": "UTC",
            "locale": "en",
        },
    })


def loadFromFolder(folder: Path) -> None:
    """Merge every config/<name>.py into the store under <name>."""
    if not folder.is_dir():
        return
    for file in sorted(folder.glob("*.py")):
        if file.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(f"venom_project_config.{file.stem}", file)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        values = getattr(module, "config", None)
        if not isinstance(values, dict):
            raise TypeError(
                f"{file} must define a dict named `config`, like Laravel's config files return an array.")
        _store[file.stem] = {**_store.get(file.stem, {}), **values}


def loadFromCache(file: Path) -> bool:
    """The configuration `venom config:cache` wrote, in place of config/*.py. False when there is none."""
    import json

    if not file.is_file():
        return False
    values = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        return False
    _store.clear()
    _store.update(values)
    return True


def config(key: str | None = None, default: Any = None) -> Any:
    if not _store:
        loadDefaults()
    if key is None:
        return dict(_store)
    current: Any = _store
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def setConfig(key: str, value: Any) -> None:
    """config(['app.debug' => true]) in Laravel; here config.set('app.debug', True)."""
    if not _store:
        loadDefaults()
    parts = key.split(".")
    current = _store
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value


class ConfigRepository:
    """`config: ctx.Config` in an action: config.get('app.name'), config.set('app.debug', True)."""

    def get(this, key: str, default: Any = None) -> Any:
        return config(key, default)

    def has(this, key: str) -> bool:
        return config(key, _MISSING) is not _MISSING

    def set(this, key: str, value: Any) -> None:
        parts = key.split(".")
        current = _store
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = value

    def all(this) -> dict[str, Any]:
        return config()


_MISSING = object()

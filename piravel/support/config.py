"""`config('app.name')`: dotted access into the application's configuration."""

from __future__ import annotations

from typing import Any

from piravel.support.env import env

_store: dict[str, Any] = {}


def loadDefaults() -> None:
    _store.clear()
    _store.update({
        "app": {
            "name": env("APP_NAME", "Piravel"),
            "env": env("APP_ENV", "production"),
            "debug": bool(env("APP_DEBUG", False)),
            "url": env("APP_URL", "http://localhost:8000"),
        },
    })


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

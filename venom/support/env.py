"""A small .env loader and the `env()` helper. Existing environment wins."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off", ""}


def loadEnv(path: Path) -> None:
    if not path.is_file():
        return
    for rawLine in path.read_text(encoding="utf-8").splitlines():
        line = rawLine.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def env(key: str, default: Any = None) -> Any:
    value = os.environ.get(key)
    if value is None:
        return default
    lowered = value.lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE and lowered != "":
        return False
    if lowered == "null":
        return None
    return value

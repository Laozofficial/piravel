"""`view('posts.index', {'posts': posts})`.

Until piravel-blade lands this is a deliberately tiny renderer: it loads
resources/views/<name>.blade.html and substitutes `{{ $name }}` and
`{{ $name.attr }}` with HTML-escaped values. Directives come with the compiler.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

from piravel.support.config import config

_ESCAPED_VARIABLE = re.compile(r"\{\{\s*\$([A-Za-z_][\w.]*)\s*\}\}")
_RAW_VARIABLE = re.compile(r"\{!!\s*\$([A-Za-z_][\w.]*)\s*!!\}")

_viewPaths: list[Path] = []


def setViewPaths(paths: list[Path]) -> None:
    _viewPaths[:] = paths


def viewPath(name: str) -> Path:
    relativePath = name.replace(".", "/")
    for base in _viewPaths:
        for extension in (".blade.html", ".html"):
            candidate = base / f"{relativePath}{extension}"
            if candidate.is_file():
                return candidate
    searched = ", ".join(str(path) for path in _viewPaths) or "(no view paths registered)"
    raise FileNotFoundError(
        f"View [{name}] not found. Looked for {relativePath}.blade.html in: {searched}.\n"
        f"Create resources/views/{relativePath}.blade.html or check the name passed to view()."
    )


def view(name: str, data: dict[str, Any] | None = None) -> str:
    data = {"appName": config("app.name"), **(data or {})}
    source = viewPath(name).read_text(encoding="utf-8")
    source = _RAW_VARIABLE.sub(lambda match: str(_lookup(data, match.group(1))), source)
    return _ESCAPED_VARIABLE.sub(lambda match: html.escape(str(_lookup(data, match.group(1)))), source)


def _lookup(data: dict[str, Any], dotted: str) -> Any:
    node: Any = data
    for part in dotted.split("."):
        if isinstance(node, dict):
            node = node.get(part, "")
        else:
            node = getattr(node, part, "")
        if callable(node):
            node = node()
    return node

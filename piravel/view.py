"""`view('posts.index', {'posts': posts})`, rendered by Blade.

Templates live in resources/views as <name>.blade.html and are compiled to Python by
piravel-blade (https://github.com/Laozofficial/piravel-blade), Piravel's illuminate/view.
Compiled templates are cached in storage/framework/views when that folder exists.

    from piravel import Blade
    Blade.directive('money', lambda expression: f"__e(f'NGN {{{expression}:,.2f}}')")
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from starlette.responses import HTMLResponse

from piravel_blade import Blade as BladeFactory
from piravel_blade import View as BladeView

from piravel.support.config import config

Blade = BladeFactory()
Blade.environment = lambda: str(config("app.env", "production"))
Blade.errors = lambda: _errorsFromContext()
Blade.csrfToken = lambda: _tokenFromContext()
Blade.authCheck = lambda *guard: _userFromContext() is not None


def setViewPaths(paths: list[Path], cachePath: Path | None = None) -> None:
    Blade.paths = [Path(path) for path in paths]
    Blade.cachePath = cachePath if cachePath and cachePath.parent.exists() else None
    # Forget what was compiled for the previous paths; the files on disk stay until view:clear
    Blade._compiled.clear()
    Blade._strings.clear()


def viewPath(name: str) -> Path:
    return Blade.find(name)


def viewExists(name: str) -> bool:
    return Blade.exists(name)


class View:
    """What view() returns: renders on demand, answers as an HTML response, chains with_()."""

    def __init__(this, inner: BladeView) -> None:
        this.inner = inner
        this.name = inner.name

    def with_(this, key: str | dict[str, Any], value: Any = None) -> "View":
        this.inner.with_(key, value)
        return this

    def render(this) -> str:
        return this.inner.render()

    def toResponse(this, status: int = 200, headers: dict[str, str] | None = None) -> HTMLResponse:
        return HTMLResponse(this.render(), status_code=status, headers=headers)

    def __str__(this) -> str:
        return this.render()

    def __html__(this) -> str:
        return this.render()

    def __contains__(this, text: str) -> bool:
        return text in this.render()


def view(name: str, data: dict[str, Any] | None = None) -> View:
    merged = {"appName": config("app.name"), **(data or {})}
    return View(Blade.make(name, merged))


def _context():
    from piravel.foundation.context import context

    try:
        return context()
    except LookupError:
        return None


def _errorsFromContext() -> dict[str, list[str]]:
    current = _context()
    errors = current.get("errors") if current is not None else None
    if not errors:
        return {}
    if hasattr(errors, "toDict"):
        errors = errors.toDict()
    return {field: (messages if isinstance(messages, list) else [str(messages)]) for field, messages in dict(errors).items()}


def _tokenFromContext() -> str:
    current = _context()
    token = current.get("csrfToken") if current is not None else None
    return str(token or "")


def _userFromContext() -> Any:
    current = _context()
    return current.get("user") if current is not None else None

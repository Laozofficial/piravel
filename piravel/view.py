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


def _shareHelpers() -> None:
    """Templates call the same helpers controllers do: session('status'), old('email'), auth().user(), route('home')."""
    from piravel.support import helpers

    Blade.share({name: getattr(helpers, name) for name in (
        "session", "auth", "old", "csrf_token", "csrf_field", "method_field", "route", "url",
        "class_basename")})
    Blade.share("config", config)
    from piravel.translation import __, trans, trans_choice

    Blade.share({"__": __, "trans": trans, "trans_choice": trans_choice})


_shareHelpers()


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
    merged = {"appName": config("app.name"), "errors": _errorsFromContext(), **(data or {})}
    return View(Blade.make(name, merged))


def _context():
    from piravel.foundation.context import context

    try:
        return context()
    except LookupError:
        return None


def _errorsFromContext() -> Any:
    """$errors in a view: a MessageBag of the errors flashed to the session by redirect().withErrors(),
    so templates read $errors->any(), $errors->first('email') and @error('email') like Laravel's."""
    from piravel_validation import MessageBag

    current = _context()
    if current is None:
        return MessageBag()
    errors = current.get("errors")
    if not errors:
        session = current.get("session")
        errors = session.get("errors") if session is not None else None
    if not errors:
        return MessageBag()
    if isinstance(errors, MessageBag):
        return errors
    if hasattr(errors, "toDict"):
        errors = errors.toDict()
    return MessageBag({field: (messages if isinstance(messages, list) else [str(messages)])
                       for field, messages in dict(errors).items()})


def _tokenFromContext() -> str:
    """@csrf: the session's token."""
    current = _context()
    if current is None:
        return ""
    session = current.get("session")
    if session is not None:
        return str(session.token())
    return str(current.get("csrfToken") or "")


def _userFromContext() -> Any:
    """@auth / @guest: the logged-in user of the default guard."""
    current = _context()
    if current is None:
        return None
    if current.has("user"):
        return current.get("user")
    from piravel.auth import currentAuth

    try:
        return currentAuth().user()
    except Exception:
        return None

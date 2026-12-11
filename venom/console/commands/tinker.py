"""venom tinker: a Python prompt inside the booted application, as artisan tinker is.

Models from app/Models, every venom export (Str, Carbon, Http, Cache, ...), `app`, `config` and
whatever the app's service providers offer through tinkerNames() (VenomORM's adds DB, Schema and
its model classes) are already imported. IPython is used when it is installed; otherwise the standard prompt.

    venom tinker
    >>> User.query().count()
    >>> Post.factory().count(3).create()

    venom tinker --execute="print(User.query().count())"
"""

from __future__ import annotations

import code
import contextlib
import importlib
import inspect
import sys
from typing import Any

from venom.console import Command
from venom.support.project import bootApplication


def tinkerNamespace(app: Any) -> dict[str, Any]:
    import venom
    from venom.support.config import config

    namespace: dict[str, Any] = {name: getattr(venom, name) for name in getattr(venom, "__all__", []) if hasattr(venom, name)}
    namespace.update({"app": app, "config": config, "venom": venom})
    for provider in getattr(app, "providers", None) or []:
        offered = getattr(provider, "tinkerNames", None)
        if callable(offered):
            namespace.update(offered())
    models = app.pathFor("models")
    modelsModule = app.moduleFor("models")
    if models.is_dir():
        for file in sorted(models.glob("*.py")):
            if file.name.startswith("_"):
                continue
            try:
                module = importlib.import_module(f"{modelsModule}.{file.stem}")
            except Exception:  # noqa: BLE001  (one broken model must not keep the prompt from opening)
                continue
            for name, value in inspect.getmembers(module, inspect.isclass):
                if value.__module__ == module.__name__:
                    namespace[name] = value
    return namespace


class TinkerCommand(Command):
    signature = (
        "tinker"
        " {--execute= : Run this code and exit instead of opening the prompt}"
        " {--plain : Use the standard Python prompt even when IPython is installed}"
    )
    description = "Interact with your application"

    def handle(this) -> int:
        app = bootApplication()
        namespace = tinkerNamespace(app)
        source = this.option("execute")
        if source:
            return this._execute(source, namespace)
        banner = (f"Venom tinker. Python {sys.version.split()[0]}. "
                  f"Loaded: {', '.join(sorted(name for name, value in namespace.items() if inspect.isclass(value) and value.__module__.startswith('app.'))) or 'no models yet'}."
                  "\nType exit() or press Ctrl+Z then Enter (Ctrl+D on macOS and Linux) to leave.")
        if not this.option("plain"):
            try:
                from IPython import start_ipython  # type: ignore[import-not-found]

                this.line(banner)
                start_ipython(argv=[], user_ns=namespace)
                return 0
            except ImportError:
                pass
        console = code.InteractiveConsole(namespace)
        try:
            console.interact(banner=banner, exitmsg="")
        except SystemExit:
            pass
        return 0

    def _execute(this, source: str, namespace: dict[str, Any]) -> int:
        stream = getattr(this.output, "stream", sys.stdout)
        with contextlib.redirect_stdout(stream):
            try:
                compiled = compile(source, "<tinker>", "eval")
            except SyntaxError:
                compiled = None
            try:
                if compiled is not None:
                    result = eval(compiled, namespace)  # noqa: S307  (the developer's own code, from their own terminal)
                    if result is not None:
                        print(repr(result))
                else:
                    exec(compile(source, "<tinker>", "exec"), namespace)  # noqa: S102
            except Exception as error:  # noqa: BLE001
                from venom.foundation.errors import Solutions

                this.error(f"{type(error).__name__}: {error}")
                solution = Solutions.find(error)
                if solution is not None:
                    this.comment(f"{solution.title}. {solution.solution}")
                    if solution.command:
                        this.line(f"  {solution.command}")
                return 1
        return 0

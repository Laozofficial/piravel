"""ASGI factory used by `piravel serve`: uvicorn piravel.foundation.asgi:create --factory

A project's own entry point is public/index.py, which builds the app from
bootstrap/app.py. This factory uses that file when it exists so both paths boot
the same Application object.
"""

import importlib
import sys

from piravel.foundation.application import Application
from piravel.support.project import basePath


def create():
    root = basePath()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    if (root / "bootstrap" / "app.py").is_file():
        bootstrap = importlib.import_module("bootstrap.app")
        application = getattr(bootstrap, "app", None)
        if isinstance(application, Application):
            return application.asgi()
    return Application(root).asgi()

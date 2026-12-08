"""ASGI factory used by `piravel serve`: uvicorn piravel.foundation.asgi:create --factory

A project's own entry point is public/index.py, which builds the app from
bootstrap/app.py. This factory uses that file when it exists so both paths boot
the same Application object.
"""

from piravel.support.project import bootApplication


def create():
    return bootApplication().asgi()

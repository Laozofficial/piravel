"""ASGI factory used by `piravel serve` and by any server: uvicorn piravel.foundation.asgi:create --factory"""

from piravel.foundation.application import Application
from piravel.support.project import basePath


def create():
    return Application(basePath()).asgi()

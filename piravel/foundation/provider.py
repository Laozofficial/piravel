"""Service providers: the place an application wires itself up.

bootstrap/providers.py lists them. The application calls register() on every
provider first, then boot() on every provider, exactly as Laravel does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from piravel.foundation.application import Application


class ServiceProvider:
    def __init__(this, app: "Application") -> None:
        this.app = app

    def register(this) -> None:
        pass

    def boot(this) -> None:
        pass

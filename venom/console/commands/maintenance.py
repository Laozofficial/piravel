"""`venom down` and `venom up`: maintenance mode, as Artisan has it.

    venom down --secret=let-me-in --retry=60
    venom down --render=errors.503 --refresh=15
    venom down --redirect=/status
    venom up
"""

from __future__ import annotations

import secrets
import time

from venom.console import Command
from venom.foundation.maintenance import MaintenanceMode
from venom.support.project import basePath, projectApplication


def _mode() -> MaintenanceMode:
    """The project's down file, found without building an application (it may not boot)."""
    return MaintenanceMode(basePath() / "storage")


class DownCommand(Command):
    signature = (
        "down"
        " {--redirect= : The path that users should be redirected to}"
        " {--render= : The view that should be prerendered for display during maintenance mode}"
        " {--retry= : The number of seconds after which the request may be retried}"
        " {--refresh= : The number of seconds after which the browser may refresh}"
        " {--secret= : The secret phrase that may be used to bypass maintenance mode}"
        " {--with-secret : Generate a random secret phrase that may be used to bypass maintenance mode}"
        " {--status=503 : The status code that should be used when returning the maintenance mode response}"
    )
    description = "Put the application into maintenance / demo mode"

    def handle(this) -> int:
        mode = _mode()
        if mode.active():
            this.comment("Application is already down.")
            return 0
        secret = this.option("secret") or (secrets.token_urlsafe(24) if this.option("with-secret") else None)
        payload = {
            "time": int(time.time()),
            "redirect": this.option("redirect") or None,
            "retry": _integer(this.option("retry")),
            "refresh": _integer(this.option("refresh")),
            "secret": secret,
            "status": _integer(this.option("status")) or 503,
            "template": this._prerender() if this.option("render") else None,
        }
        mode.activate(payload)
        this.info("Application is now in maintenance mode.")
        if secret:
            this.line(f"You may bypass maintenance mode via [{_baseUrl()}/{secret}].")
        return 0

    def _prerender(this) -> str:
        """The view as HTML now, so a request during maintenance needs no working app to show it."""
        from venom.foundation import application as applicationModule

        running = applicationModule._current
        try:
            projectApplication(fresh=True).boot()
            from venom.view import view

            name = str(this.option("render"))
            return view(name.replace("::", "."), {"retryAfter": this.option("retry")}).render()
        finally:
            if running is not None:
                applicationModule._current = running


class UpCommand(Command):
    signature = "up"
    description = "Bring the application out of maintenance mode"

    def handle(this) -> int:
        if not _mode().deactivate():
            this.comment("Application is already up.")
            return 0
        this.info("Application is now live.")
        return 0


def _integer(value) -> int | None:
    if value in (None, "", False, True):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _baseUrl() -> str:
    from venom.support.config import config

    return str(config("app.url") or "http://localhost").rstrip("/")

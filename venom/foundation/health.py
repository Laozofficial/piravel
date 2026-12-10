"""The health route: GET /up answers 200 while the application works, for load balancers and
uptime monitors, as Laravel 11's withRouting(health: '/up') does.

It dispatches DiagnosingHealth first, so an app can add its own checks:

    Event.listen(DiagnosingHealth, lambda event: DB.select('select 1'))

A listener that raises turns the answer into a 500.
"""

from __future__ import annotations

from typing import Any

_PAGE = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{title}</title>"
         "<style>body{{font-family:system-ui,sans-serif;display:flex;min-height:100vh;align-items:center;"
         "justify-content:center;margin:0;color:#333}}p{{font-size:1.25rem}}span{{color:{color}}}</style></head>"
         "<body><p><span>&#9679;</span> {message}</p></body></html>")


class DiagnosingHealth:
    """Dispatched each time the health route is hit. Listeners raise to report the app as down."""


class HealthCheck:
    """The health route's action: plain data, so the route cache can rebuild it."""

    def __call__(this) -> Any:
        from starlette.responses import HTMLResponse

        from venom.events import Event

        try:
            Event.dispatch(DiagnosingHealth())
        except Exception as error:  # noqa: BLE001  (any failing check means the app is not healthy)
            from venom.support.helpers import report

            report(error)
            return HTMLResponse(_PAGE.format(title="Application Down", color="#dc2626",
                                             message="Application experiencing problems."), status_code=500)
        return HTMLResponse(_PAGE.format(title="Application Up", color="#16a34a", message="Application up."))

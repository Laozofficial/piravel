"""HTTP exceptions and `abort()`.

    abort(404)
    abort(403, 'Not yours.')
    throw(HttpException(422, 'Nope'))
"""

from __future__ import annotations

from typing import Any

STATUS_TEXTS = {
    400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
    409: "Conflict", 410: "Gone", 419: "Page Expired", 422: "Unprocessable Content", 429: "Too Many Requests",
    500: "Server Error", 503: "Service Unavailable",
}


class HttpException(Exception):
    def __init__(this, status: int, message: str | None = None, headers: dict[str, str] | None = None) -> None:
        super().__init__(message or STATUS_TEXTS.get(status, "Error"))
        this.status = status
        this.message = message or STATUS_TEXTS.get(status, "Error")
        this.headers = dict(headers or {})


class TokenMismatchException(HttpException):
    def __init__(this, message: str = "CSRF token mismatch.") -> None:
        super().__init__(419, message)


def abort(status: int, message: str | None = None, headers: dict[str, str] | None = None) -> Any:
    raise HttpException(status, message, headers)


def abortIf(condition: Any, status: int, message: str | None = None) -> None:
    if condition:
        abort(status, message)


def abortUnless(condition: Any, status: int, message: str | None = None) -> None:
    if not condition:
        abort(status, message)

"""Form method spoofing, as Laravel does it.

HTML forms can only send GET and POST, so an edit or delete form posts a hidden `_method`
field (what `@method('PUT')` writes). This layer sits in front of the router: a POST whose
`_method` field, or `X-HTTP-Method-Override` header, says PUT, PATCH or DELETE is routed as
that method, and request.method reports it. The body is read once and handed on untouched.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs

SPOOFABLE = {"PUT", "PATCH", "DELETE"}
# The value after the part's own headers; lazy, so it stops at this part and never reads the next.
MULTIPART_FIELD = re.compile(rb'name="_method"\r\n(?:[^\r\n]+\r\n)*?\r\n([A-Za-z]+)\r\n')

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]


class MethodSpoofing:
    def __init__(this, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        this.app = app

    async def __call__(this, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await this.app(scope, receive, send)
            return

        headers = {name.lower(): value for name, value in scope.get("headers", [])}
        body, replay = await _readBody(receive)
        method = spoofedMethod(headers, body)
        if method:
            scope = {**scope, "method": method}
        await this.app(scope, replay, send)


def spoofedMethod(headers: dict[bytes, bytes], body: bytes) -> str | None:
    """PUT, PATCH or DELETE when the request asks for it, else None."""
    override = headers.get(b"x-http-method-override", b"").decode("latin-1").strip()
    candidate = override or _fieldValue(headers.get(b"content-type", b""), body)
    candidate = (candidate or "").upper()
    return candidate if candidate in SPOOFABLE else None


def _fieldValue(contentType: bytes, body: bytes) -> str | None:
    if contentType.startswith(b"application/x-www-form-urlencoded"):
        values = parse_qs(body.decode("utf-8", "replace")).get("_method")
        return values[0] if values else None
    if contentType.startswith(b"multipart/form-data"):
        match = MULTIPART_FIELD.search(body)
        return match.group(1).decode() if match else None
    return None


async def _readBody(receive: Receive) -> tuple[bytes, Receive]:
    """Read the whole body, and give back a receive() that hands it to the app as one message."""
    chunks: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] != "http.request":
            # The client went away before the body arrived: pass that on as it is.
            async def disconnected() -> dict[str, Any]:
                return message
            return b"", disconnected
        chunks.append(message.get("body", b""))
        if not message.get("more_body", False):
            break
    body = b"".join(chunks)
    delivered = False

    async def replay() -> dict[str, Any]:
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return body, replay

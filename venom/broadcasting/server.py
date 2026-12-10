"""Venom's websocket server for broadcasting: `venom broadcast:serve`.

It speaks the Pusher protocol, so Laravel Echo and pusher-js connect to it without changes:

    ws://host:8080/app/{key}                    browsers connect and subscribe here
    POST /apps/{appId}/events                   the app publishes an event (signed, Pusher HTTP API)
    POST /apps/{appId}/batch_events             several events at once
    GET  /apps/{appId}/channels                 occupied channels
    GET  /apps/{appId}/channels/{channel}       one channel's subscriber count
    GET  /apps/{appId}/channels/{channel}/users the members of a presence channel
    GET  /up                                    health check

Private and presence subscriptions carry the signature the app's /broadcasting/auth handed out,
checked here with the app's secret. Client events (`client-typing`) pass between the members of a
private or presence channel. One server process holds every connection in memory; run one per
app and point every app worker at it.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import random
import time
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from venom.broadcasting import pusherAuthSignature, socketSignature

ACTIVITY_TIMEOUT = 30
AUTH_TIMESTAMP_GRACE = 600


class Connection:
    def __init__(this, websocket: WebSocket, app: dict[str, Any]) -> None:
        this.websocket = websocket
        this.app = app
        this.socketId = f"{random.randint(1, 10**9)}.{random.randint(1, 10**9)}"
        this.channels: set[str] = set()
        this.lock = asyncio.Lock()

    async def send(this, message: dict[str, Any]) -> bool:
        try:
            async with this.lock:
                await this.websocket.send_text(json.dumps(message, separators=(",", ":")))
            return True
        except Exception:  # noqa: BLE001  (a closed socket: it is dropped by the caller)
            return False


class ChannelManager:
    """Who is subscribed to what, for one app."""

    def __init__(this) -> None:
        this.channels: dict[str, dict[str, Connection]] = {}
        this.members: dict[str, dict[str, dict[str, Any]]] = {}

    def subscribe(this, channel: str, connection: Connection, member: dict[str, Any] | None = None) -> bool:
        """Returns True when the member is new to a presence channel (their first connection to it)."""
        this.channels.setdefault(channel, {})[connection.socketId] = connection
        connection.channels.add(channel)
        if member is None:
            return False
        members = this.members.setdefault(channel, {})
        isNew = all(str(entry["user_id"]) != str(member["user_id"]) for entry in members.values())
        members[connection.socketId] = member
        return isNew

    def unsubscribe(this, channel: str, connection: Connection) -> dict[str, Any] | None:
        """Returns the presence member when this was their last connection to the channel."""
        subscribers = this.channels.get(channel, {})
        subscribers.pop(connection.socketId, None)
        if not subscribers:
            this.channels.pop(channel, None)
        connection.channels.discard(channel)
        members = this.members.get(channel)
        if not members:
            return None
        member = members.pop(connection.socketId, None)
        if not members:
            this.members.pop(channel, None)
        if member and all(str(entry["user_id"]) != str(member["user_id"]) for entry in (members or {}).values()):
            return member
        return None

    def presence(this, channel: str) -> dict[str, Any]:
        unique: dict[str, Any] = {}
        for member in this.members.get(channel, {}).values():
            unique[str(member["user_id"])] = member.get("user_info") or {}
        return {"presence": {"ids": list(unique), "hash": unique, "count": len(unique)}}

    async def publish(this, channel: str, message: dict[str, Any], exceptSocket: str | None = None) -> None:
        for socketId, connection in list(this.channels.get(channel, {}).items()):
            if socketId == exceptSocket:
                continue
            if not await connection.send(message):
                this.unsubscribe(channel, connection)


class BroadcastServer:
    def __init__(this, apps: list[dict[str, Any]], allowedOrigins: list[str] | None = None) -> None:
        this.apps = [app for app in apps if app.get("key") and app.get("secret")]
        if not this.apps:
            raise ValueError("The broadcast server needs an app with a key and a secret. Run `venom install:broadcasting`.")
        this.allowedOrigins = allowedOrigins or ["*"]
        this.managers: dict[str, ChannelManager] = {str(app["app_id"]): ChannelManager() for app in this.apps}

    def appByKey(this, key: str) -> dict[str, Any] | None:
        return next((app for app in this.apps if app["key"] == key), None)

    def appById(this, appId: str) -> dict[str, Any] | None:
        return next((app for app in this.apps if str(app["app_id"]) == str(appId)), None)

    def manager(this, app: dict[str, Any]) -> ChannelManager:
        return this.managers[str(app["app_id"])]

    # Websockets ------------------------------------------------------------------------------------

    async def websocket(this, websocket: WebSocket) -> None:
        app = this.appByKey(websocket.path_params["key"])
        await websocket.accept()
        if app is None:
            await websocket.send_text(json.dumps({"event": "pusher:error", "data": {"code": 4001, "message": "Application does not exist"}}))
            await websocket.close(code=4001)
            return
        if not this._originAllowed(websocket.headers.get("origin")):
            await websocket.send_text(json.dumps({"event": "pusher:error", "data": {"code": 4009, "message": "Origin not allowed"}}))
            await websocket.close(code=4009)
            return
        connection = Connection(websocket, app)
        manager = this.manager(app)
        await connection.send({"event": "pusher:connection_established",
                               "data": json.dumps({"socket_id": connection.socketId, "activity_timeout": ACTIVITY_TIMEOUT})})
        try:
            while True:
                text = await websocket.receive_text()
                try:
                    message = json.loads(text)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    await this.handle(connection, manager, message)
        except WebSocketDisconnect:
            pass
        finally:
            for channel in list(connection.channels):
                await this._leave(manager, channel, connection)

    async def handle(this, connection: Connection, manager: ChannelManager, message: dict[str, Any]) -> None:
        event = str(message.get("event") or "")
        data = message.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                pass
        data = data if isinstance(data, dict) else {}
        if event == "pusher:ping":
            await connection.send({"event": "pusher:pong", "data": "{}"})
        elif event == "pusher:subscribe":
            await this._subscribe(connection, manager, data)
        elif event == "pusher:unsubscribe":
            await this._leave(manager, str(data.get("channel") or ""), connection)
        elif event.startswith("client-"):
            await this._clientEvent(connection, manager, event, message)

    async def _subscribe(this, connection: Connection, manager: ChannelManager, data: dict[str, Any]) -> None:
        channel = str(data.get("channel") or "")
        if not channel:
            return
        member = None
        if channel.startswith(("private-", "presence-")):
            channelData = data.get("channel_data")
            signed = socketSignature(connection.app["secret"], connection.socketId, channel,
                                     channelData if channel.startswith("presence-") else None)
            expected = f"{connection.app['key']}:{signed}"
            if not hmac.compare_digest(expected, str(data.get("auth") or "")):
                await connection.send({"event": "pusher:subscription_error", "channel": channel,
                                       "data": json.dumps({"type": "AuthError", "error": "Invalid signature", "status": 401})})
                return
            if channel.startswith("presence-"):
                try:
                    member = json.loads(channelData or "")
                except ValueError:
                    member = None
                if not isinstance(member, dict) or "user_id" not in member:
                    await connection.send({"event": "pusher:subscription_error", "channel": channel,
                                           "data": json.dumps({"type": "AuthError", "error": "Invalid channel data", "status": 401})})
                    return
        isNew = manager.subscribe(channel, connection, member)
        succeeded = manager.presence(channel) if member is not None else {}
        await connection.send({"event": "pusher_internal:subscription_succeeded", "channel": channel,
                               "data": json.dumps(succeeded)})
        if member is not None and isNew:
            await manager.publish(channel, {"event": "pusher_internal:member_added", "channel": channel,
                                            "data": json.dumps({"user_id": member["user_id"], "user_info": member.get("user_info") or {}})},
                                  exceptSocket=connection.socketId)

    async def _leave(this, manager: ChannelManager, channel: str, connection: Connection) -> None:
        if channel not in connection.channels:
            return
        gone = manager.unsubscribe(channel, connection)
        if gone is not None:
            await manager.publish(channel, {"event": "pusher_internal:member_removed", "channel": channel,
                                            "data": json.dumps({"user_id": gone["user_id"]})})

    async def _clientEvent(this, connection: Connection, manager: ChannelManager, event: str, message: dict[str, Any]) -> None:
        channel = str(message.get("channel") or "")
        if not channel.startswith(("private-", "presence-")) or channel not in connection.channels:
            await connection.send({"event": "pusher:error", "data": {"code": 4301, "message": "Client events need a private or presence channel you have joined"}})
            return
        outgoing = {"event": event, "channel": channel, "data": message.get("data")}
        members = manager.members.get(channel, {})
        if connection.socketId in members:
            outgoing["user_id"] = members[connection.socketId]["user_id"]
        await manager.publish(channel, outgoing, exceptSocket=connection.socketId)

    def _originAllowed(this, origin: str | None) -> bool:
        if "*" in this.allowedOrigins or origin is None:
            return True
        host = origin.split("://", 1)[-1].split("/", 1)[0]
        return any(host == allowed or host.split(":")[0] == allowed for allowed in this.allowedOrigins)

    # The HTTP API ----------------------------------------------------------------------------------

    async def _verified(this, request: Request) -> tuple[dict[str, Any] | None, bytes, JSONResponse | None]:
        app = this.appById(request.path_params["appId"])
        if app is None:
            return None, b"", JSONResponse({"error": "Unknown app"}, 404)
        body = await request.body()
        params = dict(request.query_params)
        if params.get("auth_key") != app["key"]:
            return None, body, JSONResponse({"error": "Unknown auth_key"}, 401)
        try:
            age = abs(time.time() - int(params.get("auth_timestamp", "0")))
        except ValueError:
            age = AUTH_TIMESTAMP_GRACE + 1
        if age > AUTH_TIMESTAMP_GRACE:
            return None, body, JSONResponse({"error": "Timestamp expired"}, 401)
        if body:
            import hashlib

            if params.get("body_md5") != hashlib.md5(body).hexdigest():  # noqa: S324
                return None, body, JSONResponse({"error": "body_md5 does not match"}, 401)
        expected = pusherAuthSignature(app["secret"], request.method, request.url.path, params)
        if not hmac.compare_digest(expected, params.get("auth_signature", "")):
            return None, body, JSONResponse({"error": "Invalid signature"}, 401)
        return app, body, None

    async def events(this, request: Request) -> JSONResponse:
        app, body, failure = await this._verified(request)
        if app is None:
            return failure or JSONResponse({"error": "Unauthorized"}, 401)
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            return JSONResponse({"error": "The body is not JSON"}, 400)
        await this._publish(app, payload)
        return JSONResponse({})

    async def batchEvents(this, request: Request) -> JSONResponse:
        app, body, failure = await this._verified(request)
        if app is None:
            return failure or JSONResponse({"error": "Unauthorized"}, 401)
        try:
            batch = json.loads(body or b"{}").get("batch") or []
        except (ValueError, AttributeError):
            return JSONResponse({"error": "The body is not JSON"}, 400)
        for payload in batch:
            await this._publish(app, payload)
        return JSONResponse({"batch": [{} for _ in batch]})

    async def _publish(this, app: dict[str, Any], payload: dict[str, Any]) -> None:
        channels = payload.get("channels") or ([payload["channel"]] if payload.get("channel") else [])
        data = payload.get("data")
        message = {"event": payload.get("name"), "data": data if isinstance(data, str) else json.dumps(data)}
        manager = this.manager(app)
        for channel in channels:
            await manager.publish(channel, {**message, "channel": channel}, exceptSocket=payload.get("socket_id"))

    async def channels(this, request: Request) -> JSONResponse:
        app, _body, failure = await this._verified(request)
        if app is None:
            return failure or JSONResponse({"error": "Unauthorized"}, 401)
        prefix = request.query_params.get("filter_by_prefix", "")
        manager = this.manager(app)
        found = {name: ({"user_count": len(manager.presence(name)["presence"]["ids"])} if name.startswith("presence-") else {})
                 for name in manager.channels if name.startswith(prefix)}
        return JSONResponse({"channels": found})

    async def channel(this, request: Request) -> JSONResponse:
        app, _body, failure = await this._verified(request)
        if app is None:
            return failure or JSONResponse({"error": "Unauthorized"}, 401)
        name = request.path_params["channel"]
        manager = this.manager(app)
        count = len(manager.channels.get(name, {}))
        answer: dict[str, Any] = {"occupied": count > 0, "subscription_count": count}
        if name.startswith("presence-"):
            answer["user_count"] = len(manager.presence(name)["presence"]["ids"])
        return JSONResponse(answer)

    async def users(this, request: Request) -> JSONResponse:
        app, _body, failure = await this._verified(request)
        if app is None:
            return failure or JSONResponse({"error": "Unauthorized"}, 401)
        presence = this.manager(app).presence(request.path_params["channel"])["presence"]
        return JSONResponse({"users": [{"id": identifier} for identifier in presence["ids"]]})

    async def up(this, request: Request) -> PlainTextResponse:
        return PlainTextResponse("OK")

    def asgi(this) -> Starlette:
        return Starlette(routes=[
            WebSocketRoute("/app/{key}", this.websocket),
            Route("/apps/{appId}/events", this.events, methods=["POST"]),
            Route("/apps/{appId}/batch_events", this.batchEvents, methods=["POST"]),
            Route("/apps/{appId}/channels", this.channels, methods=["GET"]),
            Route("/apps/{appId}/channels/{channel}", this.channel, methods=["GET"]),
            Route("/apps/{appId}/channels/{channel}/users", this.users, methods=["GET"]),
            Route("/up", this.up, methods=["GET"]),
        ])


def serverFromConfig(connection: str | None = None) -> BroadcastServer:
    """The server for the app's broadcasting config: the `venom` connection, or the one named."""
    from venom.broadcasting import manager

    settings = manager.config()
    connections = settings.get("connections") or {}
    name = connection or next((key for key, value in connections.items() if (value or {}).get("driver") in ("venom", "reverb")), None)
    if name is None or name not in connections:
        raise ValueError("No broadcasting connection uses the venom driver. Run `venom install:broadcasting`.")
    config = connections[name]
    app = {"app_id": str(config.get("app_id") or ""), "key": config.get("key"), "secret": config.get("secret")}
    options = config.get("options") or {}
    return BroadcastServer([app], options.get("allowed_origins"))

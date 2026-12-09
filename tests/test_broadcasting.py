"""Broadcasting: channels, events, the Pusher signatures, the websocket server, the drivers,
channel authorization, notifications, and the install and make:test commands."""

import hashlib
import hmac
import json
import socket
import threading
import time

import pytest
from starlette.testclient import TestClient

from venom import Broadcast, Channel, Dispatchable, PresenceChannel, PrivateChannel, ShouldBroadcast, ShouldBroadcastNow, broadcast
from venom.broadcasting import (
    BroadcastException, BroadcastManager, VenomBroadcaster, manager, pusherAuthSignature, signedQuery, socketSignature,
)
from venom.broadcasting.server import BroadcastServer
from venom.support.carbon import Carbon

APP = {"app_id": "123", "key": "app-key", "secret": "app-secret"}


@pytest.fixture(autouse=True)
def cleanBroadcasting():
    yield
    manager.restore()
    manager.purge()
    manager.registry.reset()


class OrderShipped(Dispatchable, ShouldBroadcastNow):
    def __init__(this, orderId, total):
        this.orderId = orderId
        this.total = total
        this._secret = "hidden"

    def broadcastOn(this):
        return [PrivateChannel(f"orders.{this.orderId}"), Channel("dashboard")]


class Renamed(Dispatchable, ShouldBroadcastNow):
    def __init__(this, visible=True):
        this.visible = visible

    def broadcastOn(this):
        return "news"

    def broadcastAs(this):
        return "news.published"

    def broadcastWith(this):
        return {"title": "Hello", "at": Carbon.parse("2026-12-10 10:00:00")}

    def broadcastWhen(this):
        return this.visible


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


# Channels and events -----------------------------------------------------------------------------

def test_channel_names_carry_their_prefix():
    assert str(Channel("orders")) == "orders"
    assert str(PrivateChannel("orders.1")) == "private-orders.1"
    assert str(PresenceChannel("chat.1")) == "presence-chat.1"
    assert PrivateChannel("private-orders.1") == "private-orders.1"


def test_dispatching_a_should_broadcast_event_broadcasts_it():
    fake = Broadcast.fake()
    OrderShipped.dispatch(7, 99.5)
    fake.assertBroadcasted(OrderShipped)
    fake.assertBroadcastedOn(PrivateChannel("orders.7"), OrderShipped)
    fake.assertBroadcastedOn("dashboard")
    sent = fake.broadcasted(OrderShipped)[0]
    assert sent["payload"] == {"orderId": 7, "total": 99.5}


def test_broadcast_as_with_and_when():
    fake = Broadcast.fake()
    Renamed.dispatch()
    Renamed.dispatch(visible=False)
    fake.assertBroadcasted("news.published", 1)
    assert fake.sent[0]["payload"]["at"].startswith("2026-12-10T10:00:00")
    fake.assertNotBroadcasted(OrderShipped)


def test_broadcast_helper_to_others_skips_the_current_socket(monkeypatch):
    fake = Broadcast.fake()
    monkeypatch.setattr("venom.broadcasting.currentSocketId", lambda: "111.222")
    broadcast(OrderShipped(1, 5)).toOthers()
    assert fake.sent[0]["socket"] == "111.222"
    OrderShipped.broadcast(2, 5)
    assert fake.sent[1]["socket"] is None and len(fake.sent) == 2


def test_a_queued_broadcast_goes_through_the_queue(monkeypatch):
    pushed = []

    class Connection:
        def push(this, job, data=None, queue=None):
            pushed.append(job)

    class Queued(Dispatchable, ShouldBroadcast):
        def broadcastOn(this):
            return ["feed"]

    monkeypatch.setattr("venom.queue.Queue.connection", classmethod(lambda cls, name=None: Connection()))
    recorded = []
    manager.extend("memory", lambda config: type("B", (), {"broadcast": lambda s, *a: recorded.append(a)})())
    monkeypatch.setattr(manager, "getDefaultDriver", lambda: "memory")
    Queued.dispatch()
    assert len(pushed) == 1 and type(pushed[0]).__name__ == "BroadcastEvent"
    pushed[0].handle()
    assert recorded[0][0] == ["feed"] and recorded[0][1] == "Queued"


# Signatures: the examples from Pusher's documentation --------------------------------------------

def test_private_signature_matches_pushers_example_and_presence_signs_channel_data():
    secret = "7ad3773142a6692b25b8"
    assert socketSignature(secret, "1234.1234", "private-foobar") == \
        "58df8b0c36d6982b82c3ecf6b4662e34fe8c25bba48f5369f135bf843651c3a4"
    channelData = '{"user_id":10,"user_info":{"name":"Mr. Channels"}}'
    signed = hmac.new(secret.encode(), f"1234.1234:presence-foobar:{channelData}".encode(), hashlib.sha256).hexdigest()
    assert socketSignature(secret, "1234.1234", "presence-foobar", channelData) == signed


def test_http_api_signature_matches_pushers_example():
    params = {"auth_key": "278d425bdf160c739803", "auth_timestamp": "1353088179", "auth_version": "1.0",
              "body_md5": "ec365a775a4cd0599faeb73354201b6f"}
    assert pusherAuthSignature("7ad3773142a6692b25b8", "POST", "/apps/3/events", params) == \
        "da454824c97ba181a32ccc17a72625ba02771f50b50e1e7430e47a1f3f457e6c"


# The websocket server ----------------------------------------------------------------------------

def receive(websocket):
    message = json.loads(websocket.receive_text())
    if isinstance(message.get("data"), str):
        try:
            message["data"] = json.loads(message["data"])
        except ValueError:
            pass
    return message


def connect(client, key="app-key"):
    websocket = client.websocket_connect(f"/app/{key}")
    socket = websocket.__enter__()
    established = receive(socket)
    return websocket, socket, established


def signedPost(client, path, body):
    data = json.dumps(body).encode()
    return client.post(path, content=data, params=signedQuery(APP["key"], APP["secret"], "POST", path, data),
                       headers={"Content-Type": "application/json"})


def test_the_server_greets_answers_pings_and_delivers_public_events():
    client = TestClient(BroadcastServer([APP]).asgi())
    context, ws, established = connect(client)
    assert established["event"] == "pusher:connection_established"
    socketId = established["data"]["socket_id"]
    ws.send_text(json.dumps({"event": "pusher:ping", "data": {}}))
    assert receive(ws)["event"] == "pusher:pong"
    ws.send_text(json.dumps({"event": "pusher:subscribe", "data": {"channel": "news"}}))
    assert receive(ws)["event"] == "pusher_internal:subscription_succeeded"
    answer = signedPost(client, "/apps/123/events", {"name": "news.published", "channels": ["news"], "data": json.dumps({"title": "Hi"})})
    assert answer.status_code == 200
    message = receive(ws)
    assert message == {"event": "news.published", "channel": "news", "data": {"title": "Hi"}}
    assert socketId
    context.__exit__(None, None, None)


def test_the_server_refuses_bad_signatures_and_unknown_apps():
    client = TestClient(BroadcastServer([APP]).asgi())
    bad = client.post("/apps/123/events?auth_key=app-key&auth_timestamp=1&auth_version=1.0&auth_signature=x", content=b"{}")
    assert bad.status_code == 401
    context, ws, established = connect(client, key="nope")
    assert established["event"] == "pusher:error" and established["data"]["code"] == 4001


def test_private_channels_need_the_signature():
    client = TestClient(BroadcastServer([APP]).asgi())
    context, ws, established = connect(client)
    socketId = established["data"]["socket_id"]
    ws.send_text(json.dumps({"event": "pusher:subscribe", "data": {"channel": "private-orders.1", "auth": "app-key:wrong"}}))
    assert receive(ws)["event"] == "pusher:subscription_error"
    auth = "app-key:" + socketSignature(APP["secret"], socketId, "private-orders.1")
    ws.send_text(json.dumps({"event": "pusher:subscribe", "data": {"channel": "private-orders.1", "auth": auth}}))
    assert receive(ws)["event"] == "pusher_internal:subscription_succeeded"
    context.__exit__(None, None, None)


def joinPresence(ws, socketId, userId, name):
    channelData = json.dumps({"user_id": userId, "user_info": {"name": name}})
    auth = "app-key:" + socketSignature(APP["secret"], socketId, "presence-chat", channelData)
    ws.send_text(json.dumps({"event": "pusher:subscribe", "data": {"channel": "presence-chat", "auth": auth, "channel_data": channelData}}))
    return receive(ws)


def test_presence_channels_share_members_and_client_events():
    client = TestClient(BroadcastServer([APP]).asgi())
    first, ws1, hello1 = connect(client)
    second, ws2, hello2 = connect(client)
    joined = joinPresence(ws1, hello1["data"]["socket_id"], 1, "Ada")
    assert joined["data"]["presence"]["ids"] == ["1"]
    joined = joinPresence(ws2, hello2["data"]["socket_id"], 2, "Grace")
    assert joined["data"]["presence"]["count"] == 2 and joined["data"]["presence"]["hash"]["1"] == {"name": "Ada"}
    added = receive(ws1)
    assert added["event"] == "pusher_internal:member_added" and added["data"]["user_id"] == 2
    ws2.send_text(json.dumps({"event": "client-typing", "channel": "presence-chat", "data": {"typing": True}}))
    typed = receive(ws1)
    assert typed["event"] == "client-typing" and typed["user_id"] == 2
    second.__exit__(None, None, None)
    removed = receive(ws1)
    assert removed["event"] == "pusher_internal:member_removed" and removed["data"]["user_id"] == 2
    first.__exit__(None, None, None)


def test_client_events_are_refused_on_public_channels():
    client = TestClient(BroadcastServer([APP]).asgi())
    context, ws, hello = connect(client)
    ws.send_text(json.dumps({"event": "pusher:subscribe", "data": {"channel": "news"}}))
    receive(ws)
    ws.send_text(json.dumps({"event": "client-hi", "channel": "news", "data": {}}))
    assert receive(ws)["event"] == "pusher:error"
    context.__exit__(None, None, None)


# The venom driver against a real server --------------------------------------------------------------

def freePort():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_the_venom_driver_publishes_to_a_running_server():
    import uvicorn
    from websockets.sync.client import connect as wsConnect

    port = freePort()
    server = uvicorn.Server(uvicorn.Config(BroadcastServer([APP]).asgi(), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        with wsConnect(f"ws://127.0.0.1:{port}/app/app-key") as ws:
            hello = json.loads(ws.recv())
            assert hello["event"] == "pusher:connection_established"
            ws.send(json.dumps({"event": "pusher:subscribe", "data": {"channel": "dashboard"}}))
            json.loads(ws.recv())
            driver = VenomBroadcaster({**APP, "options": {"host": "127.0.0.1", "port": port}})
            driver.broadcast(["dashboard"], "OrderShipped", {"orderId": 7})
            message = json.loads(ws.recv(timeout=5))
            assert message["event"] == "OrderShipped" and json.loads(message["data"]) == {"orderId": 7}
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_an_unreachable_server_says_so():
    driver = VenomBroadcaster({**APP, "options": {"host": "127.0.0.1", "port": freePort(), "timeout": 1}})
    with pytest.raises(BroadcastException, match="broadcast:serve"):
        driver.broadcast(["x"], "E", {})


# Channel authorization -----------------------------------------------------------------------------

class FakeRequest:
    def __init__(this, user, channel, socketId="1234.1234"):
        this._user = user
        this.values = {"channel_name": channel, "socket_id": socketId}

    def input(this, key, default=None):
        return this.values.get(key, default)

    def user(this, guard=None):
        return this._user


class User:
    def __init__(this, id, name):
        this.id = id
        this.name = name

    def getAuthIdentifier(this):
        return this.id


def authed(monkeypatch, request):
    monkeypatch.setattr(manager, "_authSettings", lambda: {"key": APP["key"], "secret": APP["secret"]})
    answer = manager.auth(request)
    return answer.status_code, json.loads(answer.body)


def test_private_channel_authorization(monkeypatch):
    Broadcast.channel("orders.{orderId}", lambda user, orderId: user.id == int(orderId))
    status, body = authed(monkeypatch, FakeRequest(User(7, "Ada"), "private-orders.7"))
    assert status == 200
    assert body["auth"] == "app-key:" + socketSignature(APP["secret"], "1234.1234", "private-orders.7")
    assert authed(monkeypatch, FakeRequest(User(8, "Bob"), "private-orders.7"))[0] == 403
    assert authed(monkeypatch, FakeRequest(None, "private-orders.7"))[0] == 403
    assert authed(monkeypatch, FakeRequest(User(7, "Ada"), "private-unknown.1"))[0] == 403


def test_presence_channel_authorization_hands_out_member_info(monkeypatch):
    Broadcast.channel("chat.{roomId}", lambda user, roomId: {"name": user.name})
    status, body = authed(monkeypatch, FakeRequest(User(7, "Ada"), "presence-chat.1"))
    assert status == 200
    assert json.loads(body["channel_data"]) == {"user_id": 7, "user_info": {"name": "Ada"}}
    assert body["auth"] == "app-key:" + socketSignature(APP["secret"], "1234.1234", "presence-chat.1", body["channel_data"])


# Notifications ----------------------------------------------------------------------------------------

def test_broadcast_notifications_reach_the_users_private_channel():
    from venom.notifications import BroadcastChannel, Notification

    class InvoicePaid(Notification):
        def __init__(this, amount):
            this.amount = amount

        def via(this, notifiable):
            return ["broadcast"]

    class Member:
        id = 5

    Member.__module__ = "app.Models.Member"
    fake = Broadcast.fake()
    notification = InvoicePaid(120)
    notification.id = "abc"
    BroadcastChannel().send(Member(), notification)
    fake.assertBroadcastedOn(PrivateChannel("app.Models.Member.5"))
    sent = fake.sent[0]
    assert sent["event"].endswith("BroadcastNotificationCreated")
    assert sent["payload"]["amount"] == 120 and sent["payload"]["id"] == "abc"


# Commands -----------------------------------------------------------------------------------------------

def test_install_broadcasting_and_the_auth_route(project, console):
    from venom.console.commands.broadcasting import InstallBroadcastingCommand

    console[0].add(InstallBroadcastingCommand)
    code, out, err = run(console, "install:broadcasting")
    assert code == 0, err
    assert (project / "config/broadcasting.py").is_file() and (project / "routes/channels.py").is_file()
    env = (project / ".env").read_text(encoding="utf-8")
    assert "BROADCAST_CONNECTION=venom" in env and "BROADCAST_APP_SECRET=" in env

    from venom.foundation.application import Application
    from venom.routing.route import Router

    client = TestClient(Application(project).asgi())
    answer = client.post("/broadcasting/auth", data={"channel_name": "private-x", "socket_id": "1.1"})
    assert answer.status_code in (403, 419)


def test_make_test_writes_feature_and_unit_tests(project, console):
    from venom.console.commands.make.simple import MakeTestCommand

    console[0].add(MakeTestCommand)
    code, out, err = run(console, "make:test", "UserTest")
    assert code == 0, err
    feature = (project / "tests/Feature/UserTest.py").read_text(encoding="utf-8")
    assert "class UserTest(TestCase)" in feature and "this.get('/')" in feature
    code, out, err = run(console, "make:test", "Money", "--unit")
    assert code == 0, err
    assert "class MoneyTest(TestCase)" in (project / "tests/Unit/MoneyTest.py").read_text(encoding="utf-8")
    assert "MoneyTest" not in (project / "tests/Unit/__init__.py").read_text(encoding="utf-8")


# diffForHumans -----------------------------------------------------------------------------------------

def test_abbreviated_diff_for_humans():
    Carbon.setTestNow(Carbon.parse("2026-12-10 12:00:00"))
    try:
        assert Carbon.parse("2026-12-10 11:59:00").abbreviatedDiffForHumans() == "1 min ago"
        assert Carbon.parse("2026-12-10 09:00:00").diffForHumans(abbreviated=True) == "3 hrs ago"
        assert Carbon.parse("2026-12-10 12:05:00").abbreviatedDiffForHumans() == "in 5 mins"
        assert Carbon.parse("2026-12-10 11:59:00").diffForHumans() == "1 minute ago"
        Carbon.useAbbreviatedDiffForHumans()
        assert Carbon.parse("2026-12-08 12:00:00").diffForHumans() == "2 days ago"
        assert Carbon.parse("2026-12-10 11:59:00").diffForHumans(short=True) == "1m ago"
    finally:
        Carbon.useAbbreviatedDiffForHumans(False)
        Carbon.setTestNow(None)

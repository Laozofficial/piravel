"""The HTTP client: requests over a real local server, then Http.fake, sequences, assertions, retries and pools."""

import http.server
import json
import socketserver
import threading

import pytest

from piravel import Http
from piravel.http.client import ConnectionException, RequestException, StrayRequestException


class EchoHandler(http.server.BaseHTTPRequestHandler):
    def _reply(this):
        length = int(this.headers.get("Content-Length") or 0)
        body = this.rfile.read(length).decode() if length else ""
        if this.path.startswith("/status/"):
            status = int(this.path.split("/")[2])
            this.send_response(status)
            this.send_header("Content-Type", "application/json")
            this.end_headers()
            this.wfile.write(json.dumps({"status": status}).encode())
            return
        payload = {"method": this.command, "path": this.path, "body": body,
                   "headers": {key.lower(): value for key, value in this.headers.items()}}
        encoded = json.dumps(payload).encode()
        this.send_response(200)
        this.send_header("Content-Type", "application/json")
        this.send_header("Set-Cookie", "session=abc; Path=/")
        this.send_header("Content-Length", str(len(encoded)))
        this.end_headers()
        if this.command != "HEAD":
            this.wfile.write(encoded)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _reply

    def log_message(this, *args):
        pass


@pytest.fixture
def server():
    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        block_on_close = False
        allow_reuse_address = True

    running = Server(("127.0.0.1", 0), EchoHandler)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{running.server_address[1]}"
    running.shutdown()
    running.server_close()


@pytest.fixture(autouse=True)
def freshHttp():
    Http.newFactory()
    yield
    Http.newFactory()


def test_requests_go_over_the_wire(server):
    response = Http.get(f"{server}/users", {"page": 2, "tags": ["a", "b"]})
    assert response.ok() and response.successful() and not response.failed()
    assert response.json("method") == "GET" and response.json()["path"] == "/users?page=2&tags=a&tags=b"
    assert response["headers"]["user-agent"] == "Piravel/1.0" and response.header("content-type") == "application/json"
    assert response.cookies() == {"session": "abc"} and response.reason() == "OK"

    posted = Http.withToken("secret").acceptJson().post(f"{server}/users", {"name": "Ada", "roles": ["admin"]})
    assert posted.json("method") == "POST" and json.loads(posted.json("body")) == {"name": "Ada", "roles": ["admin"]}
    assert posted.json("headers.authorization") == "Bearer secret" and posted.json("headers.accept") == "application/json"
    assert posted.json("headers.content-type") == "application/json"

    form = Http.asForm().put(f"{server}/profile", {"name": "Ada", "meta": {"city": "Lagos"}})
    assert form.json("body") == "name=Ada&meta%5Bcity%5D=Lagos" and form.json("headers.content-type") == "application/x-www-form-urlencoded"

    multipart = Http.attach("avatar", b"PNGDATA", "avatar.png").post(f"{server}/upload", {"caption": "me"})
    assert "multipart/form-data; boundary=" in multipart.json("headers.content-type")
    assert 'filename="avatar.png"' in multipart.json("body") and 'name="caption"' in multipart.json("body")

    api = Http.baseUrl(server).withHeaders({"X-Trace": "42"}).withBasicAuth("ada", "pw")
    assert api.get("/ping").json("headers.x-trace") == "42" and api.delete("ping").json("method") == "DELETE"
    assert Http.withUrlParameters({"endpoint": server, "id": "7 x"}).get("{+endpoint}/items/{id}").json("path") == "/items/7%20x"
    assert Http.head(f"{server}/x").body() == ""

    missing = Http.get(f"{server}/status/404")
    assert missing.notFound() and missing.clientError() and missing.failed() and missing.json("status") == 404
    with pytest.raises(RequestException) as raised:
        missing.throw()
    assert raised.value.response.status() == 404
    assert missing.throwIf(False) is missing
    with pytest.raises(RequestException):
        Http.throw_().get(f"{server}/status/500")
    assert Http.get(f"{server}/status/503").serverError()

    with pytest.raises(ConnectionException):
        Http.timeout(1).get("http://127.0.0.1:1/nothing")


def test_fakes_sequences_and_assertions():
    Http.fake({
        "github.com/*": Http.response({"login": "ada"}, 200, {"X-RateLimit": "60"}),
        "api.example.com/fail": Http.response("nope", 500),
        "flaky.test/*": Http.sequence().push({"try": 1}, 503).push({"try": 2}),
        "down.test/*": Http.failedConnection(),
        "*": Http.response("fallback"),
    })
    user = Http.withToken("t").get("https://github.com/users/ada")
    assert user.json("login") == "ada" and user.header("X-RateLimit") == "60"
    assert Http.post("https://api.example.com/fail", {"a": 1}).serverError()
    assert Http.get("https://anything.test/").body() == "fallback"
    first, second = Http.get("https://flaky.test/x"), Http.get("https://flaky.test/x")
    assert first.status() == 503 and second.json("try") == 2
    with pytest.raises(ConnectionException):
        Http.get("https://down.test/x")

    Http.assertSent(lambda request: request.url() == "https://github.com/users/ada" and request.hasHeader("Authorization", "Bearer t"))
    Http.assertSent(lambda request: request.method() == "POST" and request["a"] == 1 and request.isJson())
    Http.assertSent(lambda request, response: response is not None and response.status() == 500)
    Http.assertNotSent(lambda request: "gitlab" in request.url())
    Http.assertSentCount(6)
    assert len(Http.recorded(lambda request: "flaky" in request.url())) == 2

    Http.newFactory()
    Http.fake(lambda request: Http.response({"echo": request.url()}) if "echo" in request.url() else None)
    Http.preventStrayRequests()
    assert Http.get("https://echo.test/a").json("echo") == "https://echo.test/a"
    with pytest.raises(StrayRequestException):
        Http.get("https://stray.test/")

    Http.newFactory()
    Http.fake()
    Http.assertNothingSent()
    assert Http.get("https://x.test").ok()
    Http.assertSentInOrder(["https://x.test"])


def test_retries_pools_middleware_and_macros():
    Http.disableSleep()
    attempts = {"count": 0}

    def unstable(request):
        attempts["count"] += 1
        return Http.response("busy", 503) if attempts["count"] < 3 else Http.response({"ok": True})

    Http.fake({"retry.test/*": unstable, "never.test/*": Http.response("down", 500), "conn.test/*": Http.failedConnection()})
    assert Http.retry(3, 100).get("https://retry.test/x").json("ok") is True and attempts["count"] == 3
    with pytest.raises(RequestException):
        Http.retry(2, 0).get("https://never.test/x")
    assert Http.retry(2, 0, throw=False).get("https://never.test/x").status() == 500
    with pytest.raises(ConnectionException):
        Http.retry(2, 0, when=lambda error, request: isinstance(error, ConnectionException)).get("https://conn.test/x")
    assert len(Http.recorded(lambda request: "conn.test" in request.url())) == 2

    Http.fake({"pool.test/*": lambda request: Http.response({"url": request.url()})})
    responses = Http.pool(lambda pool: [pool.as_("first").get("https://pool.test/1"), pool.as_("second").withToken("x").get("https://pool.test/2"), pool.get("https://pool.test/3")])
    assert responses["first"].json("url") == "https://pool.test/1" and responses["second"].json("url") == "https://pool.test/2" and responses[2].ok()

    seen = []
    response = (Http.withRequestMiddleware(lambda request: request.headersMap.update({"X-Signed": "yes"}) or request)
                .withResponseMiddleware(lambda response: seen.append(response.status()) or response)
                .beforeSending(lambda request, options: seen.append(request.header("X-Signed")))
                .get("https://pool.test/mw"))
    assert response.ok() and seen == ["yes", 200]
    Http.assertSent(lambda request: request.header("X-Signed") == "yes")

    Http.macro("github", lambda pending: pending.baseUrl("https://pool.test").withHeaders({"X-GitHub-Api-Version": "2022-11-28"}))
    assert Http.createPendingRequest().github().get("/repos").json("url") == "https://pool.test/repos"
    Http.globalRequestMiddleware(lambda request: request.headersMap.update({"X-Global": "1"}) or request)
    Http.get("https://pool.test/global")
    Http.assertSent(lambda request: request.url().endswith("/global") and request.header("X-Global") == "1")

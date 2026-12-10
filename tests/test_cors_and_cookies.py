"""CORS from config/cors.py, cookie encryption in the web group, the Cookie facade, middleware
priority, terminable middleware, middleware groups from config, and the health route."""

from starlette.testclient import TestClient

from venom.foundation.application import Application


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_cors_preflight_and_actual_requests_follow_the_config(project):
    write(project, "config/cors.py", """
config = {
    'paths': ['api/*'],
    'allowed_methods': ['*'],
    'allowed_origins': ['https://app.example.com'],
    'allowed_origins_patterns': [r'https://.*\\.preview\\.example\\.com'],
    'allowed_headers': ['*'],
    'exposed_headers': ['X-Total'],
    'max_age': 600,
    'supports_credentials': True,
}
""")
    write(project, "routes/api.py", "from venom import Route\n\nRoute.post('/items', lambda: {'ok': True})\n")
    write(project, "routes/web.py", "from venom import Route\n\nRoute.get('/page', lambda: 'page')\n")
    http = TestClient(Application(project).asgi())

    preflight = http.options("/api/items", headers={"Origin": "https://app.example.com",
                                                    "Access-Control-Request-Method": "POST",
                                                    "Access-Control-Request-Headers": "X-Custom"})
    assert preflight.status_code == 204
    assert preflight.headers["access-control-allow-origin"] == "https://app.example.com"
    assert preflight.headers["access-control-allow-methods"] == "POST"
    assert preflight.headers["access-control-allow-headers"] == "X-Custom"
    assert preflight.headers["access-control-allow-credentials"] == "true"
    assert preflight.headers["access-control-max-age"] == "600"

    actual = http.post("/api/items", headers={"Origin": "https://pr-7.preview.example.com"})
    assert actual.json() == {"ok": True}
    assert actual.headers["access-control-allow-origin"] == "https://pr-7.preview.example.com"
    assert actual.headers["access-control-expose-headers"] == "X-Total"

    stranger = http.post("/api/items", headers={"Origin": "https://evil.example.org"})
    assert "access-control-allow-origin" not in stranger.headers
    outside = http.get("/page", headers={"Origin": "https://app.example.com"})
    assert "access-control-allow-origin" not in outside.headers


def test_cors_defaults_allow_any_origin_on_api_paths(project):
    write(project, "routes/api.py", "from venom import Route\n\nRoute.get('/items', lambda: [])\n")
    http = TestClient(Application(project).asgi())
    response = http.get("/api/items", headers={"Origin": "https://anywhere.test"})
    assert response.headers["access-control-allow-origin"] == "*"
    preflight = http.options("/api/items", headers={"Origin": "https://anywhere.test",
                                                    "Access-Control-Request-Method": "GET"})
    assert preflight.status_code == 204 and preflight.headers["access-control-allow-origin"] == "*"


COOKIE_ROUTES = """
from starlette.responses import HTMLResponse

from venom import Cookie, Route, request, session


def setCookies():
    Cookie.queue('theme', 'dark', 60)
    Cookie.queue('plain', 'visible', 60)
    queued = Cookie.queued('theme')
    result = HTMLResponse(f'queued {queued.value} {Cookie.hasQueued("plain")}')
    result.set_cookie('direct', 'value')
    return result


def readCookies():
    return {'theme': request().cookie('theme'), 'direct': request().cookie('direct'),
            'plain': request().cookie('plain'), 'jar': Cookie.get('theme')}


def forget():
    Cookie.forget('theme')
    return 'forgotten'


def count():
    session({'count': (session('count') or 0) + 1})
    return str(session('count'))


Route.get('/set', setCookies)
Route.get('/read', readCookies)
Route.get('/forget', forget)
Route.get('/count', count)
"""


def test_cookies_are_encrypted_in_the_web_group_and_round_trip(project):
    write(project, "routes/web.py", COOKIE_ROUTES)
    application = Application.configure(project).withMiddleware(
        lambda middleware: middleware.encryptCookies(exclude=["plain"])).create()
    http = TestClient(application.asgi())

    setResponse = http.get("/set")
    assert setResponse.text == "queued dark True"
    rawHeaders = ";".join(setResponse.headers.get_list("set-cookie"))
    assert "theme=dark" not in rawHeaders and "direct=value" not in rawHeaders
    assert "plain=visible" in rawHeaders
    assert http.get("/read").json() == {"theme": "dark", "direct": "value", "plain": "visible", "jar": "dark"}

    forgotten = http.get("/forget")
    assert any(header.startswith("theme=") and "max-age=-" in header.lower()
               for header in forgotten.headers.get_list("set-cookie"))

    assert http.get("/count").text == "1"
    assert http.get("/count").text == "2"


def test_a_plaintext_cookie_reads_as_absent(project):
    write(project, "routes/web.py", COOKIE_ROUTES)
    http = TestClient(Application(project).asgi())
    http.cookies.set("theme", "dark")
    assert http.get("/read").json()["theme"] is None


def test_priority_terminate_and_groups_from_config(project):
    write(project, "app/Http/Middleware/Track.py", """
from venom import Middleware

calls = []


class First(Middleware):
    def handle(this, request, next):
        calls.append('first')
        return next(request)


class Second(Middleware):
    def handle(this, request, next):
        calls.append('second')
        return next(request)

    def terminate(this, request, response):
        calls.append(f'terminate {response.status_code}')
""")
    write(project, "config/middleware.py", """
config = {
    'groups': {'tracked': ['app.Http.Middleware.Track.First', 'app.Http.Middleware.Track.Second']},
    'aliases': {'second': 'app.Http.Middleware.Track.Second'},
}
""")
    write(project, "routes/web.py", """
from venom import Route

Route.get('/grouped', lambda: 'ok').middleware('tracked')
Route.get('/ordered', lambda: 'ok').middleware('second', 'app.Http.Middleware.Track.First')
""")
    application = Application(project)
    http = TestClient(application.asgi())
    from app.Http.Middleware.Track import First, Second, calls

    assert http.get("/grouped").text == "ok"
    assert calls == ["first", "second", "terminate 200"]
    calls.clear()
    application.middleware.priority([First, Second])
    application._pipelines.clear()
    assert http.get("/ordered").text == "ok"
    assert calls == ["first", "second", "terminate 200"]


def test_health_route_answers_and_reports_failing_checks(project):
    write(project, "routes/web.py", """
from venom import DiagnosingHealth, Event, Route

def check(event):
    import os
    if os.environ.get('VENOM_HEALTH_FAIL'):
        raise RuntimeError('database down')

Event.listen(DiagnosingHealth, check)
""")
    http = TestClient(Application(project).asgi())
    healthy = http.get("/up")
    assert healthy.status_code == 200 and "Application up" in healthy.text
    import os

    os.environ["VENOM_HEALTH_FAIL"] = "1"
    try:
        assert http.get("/up").status_code == 500
    finally:
        del os.environ["VENOM_HEALTH_FAIL"]


def test_health_route_path_is_configurable(project):
    application = Application.configure(project).withRouting(health="/status").create()
    http = TestClient(application.asgi())
    assert http.get("/status").status_code == 200
    assert http.get("/up").status_code == 404
    off = TestClient(Application.configure(project).withRouting(health=None).create().asgi())
    assert off.get("/up").status_code == 404

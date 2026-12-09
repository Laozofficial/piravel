"""response().view() renders a view with any status, as Laravel's response()->view() does."""

from starlette.testclient import TestClient

from venom.foundation.application import Application

ROUTES = """
from venom import Route, response

Route.get('/gone', lambda: response().view('welcome', {'message': 'Not here'}, 404))
"""


def test_response_view_renders_with_a_status(project):
    (project / "routes/web.py").write_text(ROUTES, encoding="utf-8")
    client = TestClient(Application(project).asgi())
    result = client.get("/gone")
    assert result.status_code == 404
    assert "<p>Not here</p>" in result.text

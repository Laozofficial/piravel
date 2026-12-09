"""HTML forms only send GET and POST. A POST carrying _method=PUT/PATCH/DELETE (what @method writes)
or an X-HTTP-Method-Override header reaches the PUT/PATCH/DELETE route, as in Laravel."""

from starlette.testclient import TestClient

from venom.foundation.application import Application

ROUTES = """
from venom import Route, ctx

Route.put('/posts/{id}', lambda id, request: {'method': request.method, 'id': id, 'title': request.input('title')})
Route.patch('/posts/{id}', lambda id: {'method': 'PATCH'})
Route.delete('/posts/{id}', lambda id: {'method': 'DELETE', 'id': id})
Route.post('/posts', lambda request: {'method': request.method, 'spoof': request.input('_method')})
"""


def client(project) -> TestClient:
    (project / "routes/web.py").write_text(ROUTES, encoding="utf-8")
    (project / "routes/api.py").write_text("", encoding="utf-8")
    return TestClient(Application(project).asgi())


def test_a_form_field_spoofs_put_and_keeps_the_other_fields(project, monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    response = client(project).post("/posts/7", data={"_method": "PUT", "title": "Hello"})
    assert response.status_code == 200
    assert response.json() == {"method": "PUT", "id": "7", "title": "Hello"}


def test_delete_and_patch_are_spoofed_case_insensitively(project, monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    app = client(project)
    assert app.post("/posts/3", data={"_method": "delete"}).json() == {"method": "DELETE", "id": "3"}
    assert app.post("/posts/3", data={"_method": "PATCH"}).json() == {"method": "PATCH"}


def test_multipart_forms_spoof_too(project, monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    response = client(project).post("/posts/9", data={"_method": "PUT", "title": "With file"},
                                    files={"cover": ("a.txt", b"hi", "text/plain")})
    assert response.json() == {"method": "PUT", "id": "9", "title": "With file"}


def test_the_override_header_works_for_api_clients(project, monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    response = client(project).post("/posts/5", headers={"X-HTTP-Method-Override": "DELETE"})
    assert response.json() == {"method": "DELETE", "id": "5"}


def test_only_put_patch_and_delete_can_be_spoofed(project, monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    # GET is not a spoofable method: the POST route answers.
    assert client(project).post("/posts", data={"_method": "GET"}).json() == {"method": "POST", "spoof": "GET"}

"""Validation through the kernel: request.validate, form requests, 422 or redirect back, uploads."""

import re

from starlette.testclient import TestClient

from piravel.foundation.application import Application

PNG_1x1 = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
           b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x01\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82")


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def client(project, **options):
    options.setdefault("raise_server_exceptions", False)
    return TestClient(Application(project).asgi(), **options)


def test_request_validate_redirects_back_with_errors_and_old_input(project):
    write(project, "resources/views/form.blade.html", """
<form method="post">
  <input name="title" value="{{ old('title') }}">
  @error('title')<p class="error">{{ $message }}</p>@enderror
  @if ($errors->any())<ul>@foreach ($errors->all() as $message)<li>{{ $message }}</li>@endforeach</ul>@endif
  <span>{{ $errors->count() }}</span>
</form>
""")
    write(project, "routes/web.py", """
from piravel import Route, view, ctx

Route.get('/posts/create', lambda: view('form'))
Route.post('/posts', lambda request: request.validate({'title': 'required|min:3', 'body': 'required'}))
""")
    http = client(project)
    assert http.get("/posts/create").status_code == 200
    answer = http.post("/posts", data={"title": "ab"}, follow_redirects=False)
    assert answer.status_code == 302 and answer.headers["location"].endswith("/posts/create")

    page = http.get("/posts/create").text
    assert 'value="ab"' in page
    assert '<p class="error">The title field must be at least 3 characters.</p>' in page
    assert "<li>The body field is required.</li>" in page
    assert "<span>2</span>" in page

    assert http.get("/posts/create").text.count("<li>") == 0  # the flash lasted one request
    assert http.post("/posts", data={"title": "Hello", "body": "text"}).json() == {"title": "Hello", "body": "text"}


def test_request_validate_answers_json_clients_with_422(project):
    write(project, "routes/api.py", """
from piravel import Route

Route.post('/posts', lambda request: request.validate({
    'title': 'required|string|max:10',
    'tags': 'array',
    'tags.*': 'string|distinct',
}, messages={'title.required': 'Give it a title.'}))
""")
    http = client(project)
    answer = http.post("/api/posts", json={"tags": ["a", "a", 3]}, headers={"Accept": "application/json"})
    assert answer.status_code == 422
    body = answer.json()
    assert body["message"].startswith("Give it a title.")
    assert body["errors"]["title"] == ["Give it a title."]
    assert body["errors"]["tags.0"] == ["The tags.0 field has a duplicate value."]
    assert body["errors"]["tags.2"] == ["The tags.2 field must be a string."]
    assert http.post("/api/posts", json={"title": "ok"}, headers={"Accept": "application/json"}).json() == {"title": "ok"}


def test_form_requests_validate_and_authorize_before_the_action(project, console):
    code, out, err = run(console, "make:request", "StorePostRequest")
    assert code == 0, err
    generated = (project / "app/Http/Requests/StorePostRequest.py").read_text(encoding="utf-8")
    assert "class StorePostRequest(FormRequest)" in generated
    write(project, "app/Http/Requests/StorePostRequest.py", """
from piravel import FormRequest, Rule, public


class StorePostRequest(FormRequest):
    @public
    def authorize(this):
        return this.header('x-role') == 'editor'

    @public
    def rules(this):
        return {
            'title': 'required|string|max:255',
            'status': ['required', Rule.in_(['draft', 'published'])],
            'slug': 'required|alpha_dash',
        }

    @public
    def prepareForValidation(this):
        if not this.filled('slug') and this.filled('title'):
            this.merge({'slug': this.string('title').lower().replace(' ', '-')})

    @public
    def attributes(this):
        return {'status': 'publication status'}
""")
    write(project, "routes/api.py", """
from piravel import Route
from app.Http.Requests import StorePostRequest

def store(request: StorePostRequest):
    return {'validated': request.validated(), 'title': request.validated('title'), 'safe': request.safe().only('slug')}

Route.post('/posts', store)
""")
    http = client(project)
    asJson = {"Accept": "application/json"}
    assert http.post("/api/posts", json={"title": "Hi"}, headers=asJson).status_code == 403
    editor = {**asJson, "X-Role": "editor"}
    invalid = http.post("/api/posts", json={"title": "Hi", "status": "archived"}, headers=editor)
    assert invalid.status_code == 422, invalid.text
    assert invalid.json()["errors"]["status"] == ["The selected publication status is invalid."]
    valid = http.post("/api/posts", json={"title": "Hello World", "status": "draft"}, headers=editor)
    assert valid.status_code == 200, valid.text
    assert valid.json() == {"validated": {"title": "Hello World", "status": "draft", "slug": "hello-world"},
                            "title": "Hello World", "safe": {"slug": "hello-world"}}


def test_database_rules_use_the_application_connection(project, console):
    write(project, "config/database.py", """
config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}
""")
    write(project, "database/__init__.py", "")
    write(project, "database/migrations/__init__.py", "")
    assert run(console, "make:auth", "--no-views")[0] == 0
    assert run(console, "migrate")[0] == 0
    write(project, "routes/api.py", """
from piravel import Route, Rule, Hash
from app.Models import User

Route.post('/seed', lambda: {'id': User.create({'name': 'Ada', 'email': 'ada@example.com', 'password': Hash.make('secret-pass')}).id})
Route.post('/users', lambda request: request.validate({'email': 'required|email|unique:users,email'}))
Route.put('/users/{user}', lambda request, user: request.validate({'email': ['required', Rule.unique('users').ignore(user)]}))
Route.post('/invites', lambda request: request.validate({'user_id': 'required|exists:users,id'}))
""")
    http = client(project)
    asJson = {"Accept": "application/json"}
    userId = http.post("/api/seed", headers=asJson).json()["id"]
    taken = http.post("/api/users", json={"email": "ada@example.com"}, headers=asJson)
    assert taken.status_code == 422 and taken.json()["errors"]["email"] == ["The email has already been taken."]
    assert http.post("/api/users", json={"email": "grace@example.com"}, headers=asJson).status_code == 200
    assert http.put(f"/api/users/{userId}", json={"email": "ada@example.com"}, headers=asJson).status_code == 200
    assert http.post("/api/invites", json={"user_id": userId}, headers=asJson).status_code == 200
    missing = http.post("/api/invites", json={"user_id": 999}, headers=asJson)
    assert missing.status_code == 422 and missing.json()["errors"]["user_id"] == ["The selected user id is invalid."]


def test_uploaded_files_reach_the_file_rules(project):
    write(project, "routes/api.py", """
from piravel import Route

def upload(request):
    data = request.validate({'avatar': 'required|image|max:10|dimensions:max_width=4', 'name': 'required'})
    avatar = request.file('avatar')
    return {'name': data['name'], 'file': avatar.getClientOriginalName(), 'mime': avatar.getMimeType(),
            'size': avatar.getSize(), 'has': request.hasFile('avatar')}

Route.post('/upload', upload)
""")
    http = client(project)
    asJson = {"Accept": "application/json"}
    good = http.post("/api/upload", data={"name": "Ada"}, files={"avatar": ("pixel.png", PNG_1x1, "image/png")}, headers=asJson)
    assert good.status_code == 200, good.text
    assert good.json() == {"name": "Ada", "file": "pixel.png", "mime": "image/png", "size": len(PNG_1x1), "has": True}
    bad = http.post("/api/upload", data={"name": "Ada"}, files={"avatar": ("notes.txt", b"hello", "text/plain")}, headers=asJson)
    assert bad.status_code == 422
    assert bad.json()["errors"]["avatar"] == ["The avatar field must be an image.", "The avatar field has invalid image dimensions."]
    assert http.post("/api/upload", data={"name": "Ada"}, headers=asJson).json()["errors"]["avatar"] == ["The avatar field is required."]


def test_the_test_case_helpers_read_validation_errors(project):
    write(project, "routes/web.py", """
from piravel import Route

Route.get('/form', lambda: 'form')
Route.post('/save', lambda request: request.validate({'name': 'required'}))
""")
    write(project, "tests/__init__.py", "")
    write(project, "tests/Feature/__init__.py", "")
    write(project, "tests/Feature/SaveTest.py", """
from piravel.testing import TestCase


class SaveTest(TestCase):
    def test_errors_are_asserted(this):
        this.get('/form')
        this.post('/save', {'name': ''}).assertRedirect('/form').assertSessionHasErrors({'name': 'required'}).assertInvalid('name')
        this.postJson('/save', {'name': ''}).assertUnprocessable().assertJsonValidationErrors(['name']).assertInvalid(['name'])
        this.postJson('/save', {'name': 'Ada'}).assertOk().assertValid('name')
""")
    import os
    import subprocess
    import sys

    completed = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/Feature/SaveTest.py"], cwd=project,
                               capture_output=True, text=True, env={**os.environ, "PIRAVEL_BASE_PATH": str(project)})
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert re.search(r"1 passed", completed.stdout)

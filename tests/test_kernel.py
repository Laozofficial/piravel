from starlette.testclient import TestClient

from piravel.foundation.application import Application


def write(project, relativePath, content):
    (project / relativePath).write_text(content, encoding="utf-8")


def client(project):
    return TestClient(Application(project).asgi())


def test_web_and_api_routes_with_injection(project):
    write(project, "routes/web.py", """
from piravel import Route, view, ctx

Route.get('/', lambda: view('welcome', {'message': 'Hi <there>'}))
Route.get('/hello/{name}', lambda name: f'Hello {name}')
Route.post('/echo', lambda request: {'got': request.input('word'), 'q': request.query('q')})
""")
    write(project, "routes/api.py", """
from piravel import Route, ctx

Route.get('/ping', lambda: {'pong': True}).name('ping')
Route.get('/who', lambda request: {'bearer': request.bearerToken(), 'json': request.wantsJson()})
""")
    http = client(project)

    home = http.get("/")
    assert home.status_code == 200
    assert "<h1>Testbed</h1>" in home.text
    assert "Hi &lt;there&gt;" in home.text

    assert http.get("/hello/Ada").text == "Hello Ada"
    assert http.post("/echo?q=1", json={"word": "yes"}).json() == {"got": "yes", "q": "1"}
    assert http.get("/api/ping").json() == {"pong": True}
    who = http.get("/api/who", headers={"Authorization": "Bearer abc", "Accept": "application/json"})
    assert who.json() == {"bearer": "abc", "json": True}


def test_controller_actions_and_resource_routes(project):
    write(project, "app/Http/Controllers/PostController.py", """
from piravel import ctx, response
from app.Http.Controllers.Controller import Controller

class PostController(Controller):
    def index(this, request: ctx.Request):
        return [{'id': 1}]

    def show(this, post):
        return {'id': post}

    def destroy(this, post):
        return response().noContent()
""")
    write(project, "routes/api.py", """
from piravel import Route
from app.Http.Controllers.PostController import PostController

Route.apiResource('posts', PostController).only(['index', 'show', 'destroy'])
""")
    http = client(project)
    assert http.get("/api/posts").json() == [{"id": 1}]
    assert http.get("/api/posts/7").json() == {"id": "7"}
    assert http.delete("/api/posts/7").status_code == 204


def test_not_found_and_redirects(project):
    write(project, "routes/web.py", """
from piravel import Route, redirect

Route.get('/old', lambda: redirect('/new'))
Route.get('/new', lambda: 'new').name('new')
Route.get('/named', lambda: redirect().route('new'))
""")
    http = client(project)
    assert http.get("/missing").status_code == 404
    assert http.get("/missing", headers={"Accept": "application/json"}).json() == {"message": "Not Found"}
    moved = http.get("/old", follow_redirects=False)
    assert moved.status_code == 302 and moved.headers["location"] == "/new"
    assert http.get("/named", follow_redirects=False).headers["location"] == "/new"


def test_debug_mode_shows_the_traceback(project):
    write(project, "routes/web.py", """
from piravel import Route

def boom():
    raise ValueError('kaboom')

Route.get('/boom', boom)
""")
    http = TestClient(Application(project).asgi(), raise_server_exceptions=False)
    failed = http.get("/boom")
    assert failed.status_code == 500
    assert "kaboom" in failed.text


def test_config_folder_providers_and_public_files(project):
    write(project, "app/Providers/AppServiceProvider.py", """
from piravel import ServiceProvider, Route

class AppServiceProvider(ServiceProvider):
    def register(this):
        this.app.registered = True

    def boot(this):
        Route.get('/from-provider', lambda: 'booted')
""")
    write(project, "bootstrap/providers.py", "providers = ['app.Providers.AppServiceProvider']\n")
    write(project, "routes/web.py", """
from piravel import Route, config

Route.get('/greet', lambda: config('app.greeting'))
""")
    application = Application(project)
    http = TestClient(application.asgi())
    assert application.registered is True
    assert http.get("/greet").text == "hello"
    assert http.get("/from-provider").text == "booted"
    assert http.get("/robots.txt").text.startswith("User-agent")

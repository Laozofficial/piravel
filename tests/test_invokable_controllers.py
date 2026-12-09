"""make:controller --invokable writes a single-action controller, and a route can point straight at it."""

from starlette.testclient import TestClient

from piravel.foundation.application import Application

ROUTES = """
from piravel import Route
from app.Http.Controllers import AboutController

Route.get('/about', AboutController)
"""


def test_an_invokable_controller_is_generated_and_routed(project, console):
    app, _stdout, _stderr = console
    assert app.run(["make:controller", "AboutController", "--invokable"]) == 0
    source = (project / "app/Http/Controllers/AboutController.py").read_text(encoding="utf-8")
    assert "def __call__(this, request: ctx.Request):" in source
    assert "return view('about')" in source

    (project / "resources/views/about.blade.html").parent.mkdir(parents=True, exist_ok=True)
    (project / "resources/views/about.blade.html").write_text("<h1>About us</h1>", encoding="utf-8")
    (project / "routes/web.py").write_text(ROUTES, encoding="utf-8")
    client = TestClient(Application(project).asgi())
    response = client.get("/about")
    assert response.status_code == 200 and "About us" in response.text


def test_generated_package_files_keep_a_blank_line_after_their_docstring(project, console):
    app, _stdout, _stderr = console
    controllers = project / "app/Http/Controllers/__init__.py"
    controllers.write_text('"""Controllers."""\n', encoding="utf-8")
    assert app.run(["make:controller", "PostController"]) == 0
    assert controllers.read_text(encoding="utf-8") == '"""Controllers."""\n\nfrom .PostController import PostController\n'


def test_stubs_import_only_what_they_use(project, console):
    app, _stdout, _stderr = console
    assert app.run(["make:model", "Post", "-m", "-f"]) == 0
    factory = (project / "database/factories/PostFactory.py").read_text(encoding="utf-8")
    assert factory.startswith("from piravel import Factory\n")
    migration = next((project / "database/migrations").glob("*create_posts_table.py")).read_text(encoding="utf-8")
    assert "from piravel.schema import id, timestamps\n" in migration

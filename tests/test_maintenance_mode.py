"""`venom down` / `venom up`, the PreventRequestsDuringMaintenance middleware and the scheduler."""

import io

from starlette.testclient import TestClient
from venom_console import Application as ConsoleApplication
from venom_console.output import Output

from venom.console.commands.maintenance import DownCommand, UpCommand
from venom.foundation.application import Application


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def artisan(*argv):
    out = io.StringIO()
    console = ConsoleApplication("Test", "0", Output(out, io.StringIO(), color=False))
    console._discovered = True
    console.add(DownCommand, UpCommand)
    return console.run(list(argv)), out.getvalue()


ROUTES = """
from venom import Route

Route.get('/', lambda: 'home')
Route.get('/status', lambda: 'status page')
Route.post('/hooks/payment', lambda: 'hook')
"""


def test_down_returns_503_with_headers_and_the_secret_bypasses_it(project):
    write(project, "routes/web.py", ROUTES)
    application = Application(project)
    http = TestClient(application.asgi())
    assert http.get("/").text == "home"

    code, output = artisan("down", "--secret=let-me-in", "--retry=60", "--refresh=15")
    assert code == 0 and "let-me-in" in output
    assert (project / "storage" / "framework" / "down").is_file()
    assert application.isDownForMaintenance()

    down = http.get("/")
    assert down.status_code == 503
    assert down.headers["retry-after"] == "60" and down.headers["refresh"] == "15"
    assert http.get("/api/anything", headers={"Accept": "application/json"}).json() == {"message": "Service Unavailable"}

    bypass = http.get("/let-me-in", follow_redirects=False)
    assert bypass.status_code == 302 and "venom_maintenance=" in bypass.headers["set-cookie"]
    assert http.get("/").text == "home"

    stranger = TestClient(application.asgi())
    assert stranger.get("/").status_code == 503
    stranger.cookies.set("venom_maintenance", "forged")
    assert stranger.get("/").status_code == 503

    assert artisan("up")[0] == 0
    assert not application.isDownForMaintenance()
    assert stranger.get("/").text == "home"
    assert "already up" in artisan("up")[1]


def test_except_paths_redirect_status_and_render(project):
    write(project, "routes/web.py", ROUTES)
    write(project, "resources/views/errors/maintenance.fang.html", "<h1>Back soon</h1>")
    application = Application.configure(project).withMiddleware(
        lambda middleware: middleware.preventRequestsDuringMaintenance(exclude=["hooks/*"])).create()
    http = TestClient(application.asgi())

    artisan("down", "--redirect=/status")
    moved = http.get("/", follow_redirects=False)
    assert moved.status_code == 302 and moved.headers["location"] == "/status"
    assert http.get("/status").status_code == 503
    assert http.post("/hooks/payment").text == "hook"
    artisan("up")

    artisan("down", "--render=errors.maintenance", "--status=200")
    rendered = http.get("/")
    assert rendered.status_code == 200 and "<h1>Back soon</h1>" in rendered.text
    artisan("up")

    code, output = artisan("down", "--with-secret")
    assert code == 0 and "bypass maintenance mode via" in output
    artisan("up")


def test_the_scheduler_skips_tasks_while_down_unless_marked(project):
    from venom.console.scheduling import Schedule

    application = Application(project)
    application.boot()
    Schedule.clear()
    normal = Schedule.call(lambda: None).everyMinute()
    always = Schedule.call(lambda: None).everyMinute().evenInMaintenanceMode()
    assert Schedule.dueEvents() == [normal, always]
    application.maintenanceMode().activate({"status": 503})
    try:
        assert Schedule.dueEvents() == [always]
    finally:
        application.maintenanceMode().deactivate()
    Schedule.clear()

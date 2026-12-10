"""config:cache, route:cache, event:cache, optimize and their :clear commands, and `about`."""

import io
import json

from starlette.testclient import TestClient
from venom_console import Application as ConsoleApplication
from venom_console.output import Output

from venom.console.commands.about import AboutCommand
from venom.console.commands.optimize import (ConfigCacheCommand, ConfigClearCommand, EventCacheCommand,
                                             EventClearCommand, OptimizeClearCommand, OptimizeCommand,
                                             RouteCacheCommand, RouteClearCommand)
from venom.console.commands.view import ViewCacheCommand, ViewClearCommand
from venom.foundation.application import Application
from venom.support.config import config


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def artisan(*argv):
    out, err = io.StringIO(), io.StringIO()
    console = ConsoleApplication("Test", "0", Output(out, err, color=False))
    console._discovered = True
    console.add(ConfigCacheCommand, ConfigClearCommand, RouteCacheCommand, RouteClearCommand, EventCacheCommand,
                EventClearCommand, OptimizeCommand, OptimizeClearCommand, ViewCacheCommand, ViewClearCommand,
                AboutCommand)
    return console.run(list(argv)), out.getvalue() + err.getvalue()


CONTROLLER = """
from venom import Controller


class PageController(Controller):
    def show(this, slug):
        return f'page {slug}'
"""


def test_route_cache_serves_routes_without_running_the_routes_file(project):
    write(project, "app/Http/Controllers/PageController.py", CONTROLLER)
    write(project, "routes/web.py", """
from venom import Route
from app.Http.Controllers.PageController import PageController

Route.get('/pages/{slug}', [PageController, 'show']).name('pages.show').whereAlpha('slug')
Route.get('/string/{slug}', 'app.Http.Controllers.PageController.PageController@show')
Route.redirect('/old', '/pages/new')
Route.view('/hello', 'welcome', {'appName': 'Venom', 'message': 'cached'})
""")
    code, output = artisan("route:cache")
    assert code == 0, output
    cached = json.loads((project / "bootstrap/cache/routes.json").read_text(encoding="utf-8"))
    assert [entry["uri"] for entry in cached["routes"]] == ["/pages/{slug}", "/string/{slug}", "/old", "/hello"]

    write(project, "routes/web.py", "raise RuntimeError('the routes file must not run while routes are cached')\n")
    application = Application(project)
    http = TestClient(application.asgi())
    assert application.routesAreCached()
    assert http.get("/pages/about").text == "page about"
    assert http.get("/pages/about1").status_code == 404
    assert http.get("/string/x").text == "page x"
    assert http.get("/old", follow_redirects=False).headers["location"] == "/pages/new"
    assert "<p>cached</p>" in http.get("/hello").text
    assert http.get("/up").status_code == 200

    assert artisan("route:clear")[0] == 0
    assert not (project / "bootstrap/cache/routes.json").exists()


def test_route_cache_refuses_closures(project):
    write(project, "routes/web.py", "from venom import Route\n\nRoute.get('/inline', lambda: 'x')\n")
    code, output = artisan("route:cache")
    assert code == 1
    assert "Unable to prepare route [GET|HEAD] /inline for serialization. Uses Closure." in output
    assert not (project / "bootstrap/cache/routes.json").exists()


def test_config_cache_is_read_instead_of_the_config_folder(project):
    assert artisan("config:cache")[0] == 0
    stored = json.loads((project / "bootstrap/cache/config.json").read_text(encoding="utf-8"))
    assert stored["app"]["greeting"] == "hello"
    write(project, "config/app.py", "config = {'greeting': 'changed'}\n")
    application = Application(project).boot()
    assert application.configurationIsCached()
    assert config("app.greeting") == "hello"
    assert artisan("config:clear")[0] == 0
    Application(project).boot()
    assert config("app.greeting") == "changed"


def test_config_cache_refuses_values_that_cannot_be_stored(project):
    write(project, "config/custom.py", "config = {'handler': object()}\n")
    code, output = artisan("config:cache")
    assert code == 1 and "config('custom.handler')" in output


EVENT = "class OrderShipped:\n    pass\n"
LISTENER = """
from app.Events.OrderShipped import OrderShipped

received = []


class SendShipmentNotification:
    def handle(this, event: OrderShipped):
        received.append(event)
"""


def test_event_cache_registers_listeners_without_discovery(project):
    write(project, "app/Events/__init__.py", "")
    write(project, "app/Events/OrderShipped.py", EVENT)
    write(project, "app/Listeners/__init__.py", "")
    write(project, "app/Listeners/SendShipmentNotification.py", LISTENER)
    assert artisan("event:cache")[0] == 0
    cached = json.loads((project / "bootstrap/cache/events.json").read_text(encoding="utf-8"))
    assert cached == {"app.Events.OrderShipped.OrderShipped":
                      ["app.Listeners.SendShipmentNotification.SendShipmentNotification"]}
    application = Application(project).boot()
    assert application.eventsAreCached()
    from venom.events import Event

    from app.Events.OrderShipped import OrderShipped

    assert Event.hasListeners(OrderShipped)
    assert artisan("event:clear")[0] == 0 and not application.eventsAreCached()


def test_optimize_and_optimize_clear_and_about(project):
    write(project, "app/Http/Controllers/PageController.py", CONTROLLER)
    write(project, "routes/web.py", """
from venom import Route
from app.Http.Controllers.PageController import PageController

Route.get('/pages/{slug}', [PageController, 'show'])
""")
    code, output = artisan("optimize")
    assert code == 0, output
    for name in ("config.json", "routes.json", "events.json"):
        assert (project / "bootstrap/cache" / name).is_file(), name
    code, output = artisan("about", "--only=cache")
    assert code == 0 and "Routes" in output and "CACHED" in output
    code, output = artisan("optimize:clear")
    assert code == 0, output
    for name in ("config.json", "routes.json", "events.json"):
        assert not (project / "bootstrap/cache" / name).exists(), name
    code, output = artisan("about")
    assert code == 0 and "NOT CACHED" in output and "Maintenance Mode" in output

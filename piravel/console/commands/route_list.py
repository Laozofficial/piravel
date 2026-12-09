from piravel.console import Command
from piravel.foundation.application import Application
from piravel.routing import Route
from piravel.support.project import NotAProject, basePath


class RouteListCommand(Command):
    signature = "route:list {--path= : Only show routes matching the given path pattern}"
    description = "List all registered routes"

    def handle(this) -> int:
        try:
            Application(basePath()).boot()
        except NotAProject as e:
            this.fail(str(e))
        rows = []
        needle = this.option("path")
        for route in Route.router.routes:
            if needle and needle not in route.uri:
                continue
            methods = "|".join(method for method in route.methods if method != "HEAD")
            rows.append([methods, route.uri, route.routeName or "", _describe(route.action), _middlewareNames(route.middlewares)])
        this.table(["Method", "URI", "Name", "Action", "Middleware"], rows)
        this.newLine()
        this.comment(f"Showing {len(rows)} routes")
        return 0


def _describe(action) -> str:
    if isinstance(action, (list, tuple)):
        controller, method = action
        return f"{getattr(controller, '__name__', controller)}@{method}"
    if isinstance(action, type):
        return action.__name__  # a single-action controller
    if action is None:
        return "(no action)"
    name = getattr(action, "__name__", "Closure")
    return "Closure" if name == "<lambda>" else f"Closure {name}"


def _middlewareNames(middlewares) -> str:
    """Aliases print as written; a middleware class given directly prints as its class name."""
    return ",".join(item if isinstance(item, str) else getattr(item, "__name__", str(item)) for item in middlewares)

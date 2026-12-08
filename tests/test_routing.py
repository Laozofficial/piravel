from piravel.routing import Route


def setup_function():
    Route.router.reset()


def test_registers_verbs_names_and_middleware():
    route = Route.get("/posts", lambda: "ok").name("posts.index").middleware("auth")
    assert route.methods == ["GET", "HEAD"]
    assert route.uri == "/posts"
    assert route.routeName == "posts.index"
    assert route.middlewares == ["auth"]
    assert Route.router.url("posts.index") == "/posts"


def test_groups_nest_prefixes_middleware_and_name_prefixes():
    with Route.prefix("admin").middleware("auth").name("admin.").group():
        Route.get("/dashboard", lambda: "ok").name("dashboard")
        with Route.prefix("reports").group():
            Route.get("/{year}", lambda year: year).name("reports.show")
    dashboard, reports = Route.router.routes
    assert dashboard.uri == "/admin/dashboard"
    assert dashboard.routeName == "admin.dashboard"
    assert dashboard.middlewares == ["auth"]
    assert reports.uri == "/admin/reports/{year}"
    assert Route.router.url("admin.reports.show", {"year": 2026}) == "/admin/reports/2026"


def test_api_resource_only_and_exclude():
    class PostController:
        pass

    Route.apiResource("posts", PostController).only(["index", "show"])
    assert [(route.uri, route.routeName) for route in Route.router.routes] == [
        ("/posts", "posts.index"),
        ("/posts/{post}", "posts.show"),
    ]
    Route.router.reset()
    Route.resource("photos", PostController).exclude(["create", "edit"])
    names = [route.routeName for route in Route.router.routes]
    assert names == ["photos.index", "photos.store", "photos.show", "photos.update", "photos.destroy"]


def test_nested_resource_uris():
    class CommentController:
        pass

    Route.apiResource("posts.comments", CommentController).only(["index", "show"])
    assert Route.router.routes[0].uri == "/posts/{post}/comments"
    assert Route.router.routes[1].uri == "/posts/{post}/comments/{comment}"

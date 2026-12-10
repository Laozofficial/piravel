"""Laravel routing parity: constraints, bindings, domains, controller groups, singletons,
shallow and scoped resources, redirects, views and the current-route helpers."""

from starlette.testclient import TestClient

from venom.foundation.application import Application
from venom.routing import Route


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def client(project, **options):
    return TestClient(Application(project).asgi(), **options)


FAKE_MODELS = '''
class Query:
    def __init__(this, rows, trashed=False):
        this.rows = list(rows)
        this.trashed = trashed

    def withTrashed(this):
        return Query(this.rows, True)

    def where(this, column, *arguments):
        value = arguments[-1]
        return Query([row for row in this.rows if str(getattr(row, column)) == str(value)], this.trashed)

    def first(this):
        visible = [row for row in this.rows if this.trashed or not row.deleted]
        return visible[0] if visible else None


class Post:
    rows = []

    def __init__(this, id, slug, userId, deleted=False):
        this.id, this.slug, this.userId, this.deleted = id, slug, userId, deleted
        Post.rows.append(this)

    @classmethod
    def resolveRouteBinding(cls, value, field=None):
        return Query(cls.rows).where(field or "id", value).first()

    @classmethod
    def query(cls):
        return Query(cls.rows)

    @classmethod
    def getRouteKeyName(cls):
        return "id"


class User:
    rows = []

    def __init__(this, id, name):
        this.id, this.name = id, name
        User.rows.append(this)

    @classmethod
    def resolveRouteBinding(cls, value, field=None):
        return next((row for row in cls.rows if str(getattr(row, field or "id")) == str(value)), None)

    def posts(this):
        return Query([post for post in Post.rows if post.userId == this.id])


User(1, "ada")
User(2, "grace")
Post(10, "first", 1)
Post(11, "second", 2)
Post(12, "gone", 1, deleted=True)
'''


def test_where_constraints_fall_through_to_the_next_route(project):
    write(project, "routes/web.py", """
from venom import Route

Route.get('/users/{id}', lambda id: f'id {id}').whereNumber('id')
Route.get('/users/{name}', lambda name: f'name {name}').whereAlpha('name')
Route.get('/kinds/{kind}', lambda kind: kind).whereIn('kind', ['movie', 'song'])
Route.get('/ids/{uuid}', lambda uuid: uuid).whereUuid('uuid')
Route.get('/tags/{tag}', lambda tag: tag).whereAlphaNumeric('tag')
Route.get('/files/{ulid}', lambda ulid: ulid).whereUlid('ulid')
Route.get('/regex/{year}', lambda year: year).where('year', '[0-9]{4}')
Route.pattern('code', '[A-Z]{3}')
Route.get('/codes/{code}', lambda code: code)
with Route.where('slug', '[a-z-]+').prefix('posts').group():
    Route.get('/{slug}', lambda slug: slug)
""")
    http = client(project)
    assert http.get("/users/42").text == "id 42"
    assert http.get("/users/ada").text == "name ada"
    assert http.get("/users/ada1").status_code == 404
    assert http.get("/kinds/movie").status_code == 200
    assert http.get("/kinds/book").status_code == 404
    assert http.get("/ids/123e4567-e89b-12d3-a456-426614174000").status_code == 200
    assert http.get("/ids/nope").status_code == 404
    assert http.get("/tags/abc123").status_code == 200
    assert http.get("/tags/abc-123").status_code == 404
    assert http.get("/files/01ARZ3NDEKTSV4RRFFQ69G5FAV").status_code == 200
    assert http.get("/files/short").status_code == 404
    assert http.get("/regex/2026").status_code == 200
    assert http.get("/regex/26").status_code == 404
    assert http.get("/codes/ABC").status_code == 200
    assert http.get("/codes/abc").status_code == 404
    assert http.get("/posts/hello-world").text == "hello-world"
    assert http.get("/posts/Hello").status_code == 404


def test_scoped_custom_keys_explicit_bindings_missing_and_trashed(project):
    write(project, "app/Models/fakes.py", FAKE_MODELS)
    write(project, "routes/web.py", """
from venom import Route, redirect
from app.Models.fakes import Post, User


def userPost(user: User, post: Post):
    return f'{user.name}:{post.slug}'


def postById(user: User, post: Post):
    return f'{user.name}:{post.id}'


def member(member):
    return f'member {member.name}'


def team(team):
    return f'team {team}'


def trashed(post: Post):
    return f'post {post.slug}'


Route.get('/users/{user}/posts/{post:slug}', userPost)
Route.get('/open/{user}/posts/{post:slug}', userPost).withoutScopedBindings()
Route.get('/scoped/{user}/posts/{post}', postById).scopeBindings()
Route.get('/unscoped/{user}/posts/{post}', postById)
Route.model('member', User)
Route.get('/members/{member}', member)
Route.bind('team', lambda value: value.upper() if value != 'none' else None)
Route.get('/teams/{team}', team)
Route.get('/missing/{post}', trashed).missing(lambda request: redirect('/lost'))
Route.get('/trashed/{post}', trashed).withTrashed()
Route.get('/live/{post}', trashed)
with Route.scopeBindings().prefix('grouped').group():
    Route.get('/{user}/posts/{post}', postById)
""")
    http = client(project)
    assert http.get("/users/1/posts/first").text == "ada:first"
    assert http.get("/users/1/posts/second").status_code == 404
    assert http.get("/open/1/posts/second").text == "ada:second"
    assert http.get("/scoped/1/posts/10").text == "ada:10"
    assert http.get("/scoped/1/posts/11").status_code == 404
    assert http.get("/unscoped/1/posts/11").text == "ada:11"
    assert http.get("/grouped/2/posts/10").status_code == 404
    assert http.get("/grouped/2/posts/11").text == "grace:11"
    assert http.get("/members/2").text == "member grace"
    assert http.get("/members/9").status_code == 404
    assert http.get("/teams/red").text == "team RED"
    assert http.get("/teams/none").status_code == 404
    missing = http.get("/missing/99", follow_redirects=False)
    assert missing.status_code == 302 and missing.headers["location"] == "/lost"
    assert http.get("/trashed/12").text == "post gone"
    assert http.get("/live/12").status_code == 404


def test_domain_routes_pass_their_parameters_and_generate_urls(project):
    write(project, "routes/web.py", """
from venom import Route

with Route.domain('{account}.example.com').group():
    Route.get('/', lambda account: f'account {account}').name('tenant.home')
    Route.get('/users/{id}', lambda account, id: f'{account} user {id}')
Route.get('/', lambda: 'main site')
""")
    application = Application(project)
    tenant = TestClient(application.asgi(), base_url="http://acme.example.com")
    assert tenant.get("/").text == "account acme"
    assert tenant.get("/users/7").text == "acme user 7"
    assert TestClient(application.asgi()).get("/").text == "main site"
    assert Route.router.url("tenant.home", {"account": "acme"}) == "http://acme.example.com/"


def test_controller_groups_singletons_shallow_and_scoped_resources():
    Route.router.reset()

    class OrderController:
        pass

    class ProfileController:
        pass

    class CommentController:
        pass

    with Route.controller(OrderController).prefix("orders").name("orders.").group():
        Route.get("/{id}", "show").name("show")
        Route.post("/", "store").name("store")
    show = Route.router.byName("orders.show")
    assert show.action == [OrderController, "show"] and show.uri == "/orders/{id}"

    Route.singleton("profile", ProfileController)
    assert [(route.methods[0], route.uri, route.routeName) for route in Route.router.routes[2:]] == [
        ("GET", "/profile", "profile.show"), ("GET", "/profile/edit", "profile.edit"), ("PUT", "/profile", "profile.update")]
    Route.router.reset()
    Route.singleton("photos.thumbnail", ProfileController).creatable()
    assert [route.routeName for route in Route.router.routes] == [
        "photos.thumbnail.create", "photos.thumbnail.store", "photos.thumbnail.show", "photos.thumbnail.edit",
        "photos.thumbnail.update", "photos.thumbnail.destroy"]
    assert Route.router.routes[0].uri == "/photos/{photo}/thumbnail/create"
    Route.router.reset()
    Route.apiSingleton("profile", ProfileController).destroyable()
    assert [route.routeName for route in Route.router.routes] == ["profile.show", "profile.update", "profile.destroy"]

    Route.router.reset()
    Route.resource("photos.comments", CommentController).shallow()
    uris = {route.routeName: route.uri for route in Route.router.routes}
    assert uris["photos.comments.index"] == "/photos/{photo}/comments"
    assert uris["photos.comments.store"] == "/photos/{photo}/comments"
    assert uris["photos.comments.show"] == "/comments/{comment}"
    assert uris["photos.comments.edit"] == "/comments/{comment}/edit"

    Route.router.reset()
    Route.resource("photos.comments", CommentController).scoped({"comment": "slug"}).only(["show"])
    route = Route.router.byName("photos.comments.show")
    assert route.uri == "/photos/{photo}/comments/{comment:slug}"
    assert route.scopeBindingsFlag is True and route.bindingFields == {"comment": "slug"}

    class Comment:
        slug = "hello"

    assert Route.router.url("photos.comments.show", {"photo": 3, "comment": Comment()}) == "/photos/3/comments/hello"


def test_redirect_view_fallback_and_current_route(project):
    write(project, "app/Http/Controllers/HereController.py", """
from venom import Route


class HereController:
    def show(this):
        return {'name': Route.currentRouteName(), 'action': Route.currentRouteAction(),
                'named': Route.currentRouteNamed('here.*'), 'has': Route.has('here.show')}
""")
    write(project, "routes/web.py", """
from venom import Route
from app.Http.Controllers.HereController import HereController

Route.redirect('/old', '/new')
Route.permanentRedirect('/older', '/newest')
Route.view('/hello', 'welcome', {'appName': 'Venom', 'message': 'hi'})
Route.get('/here', [HereController, 'show']).name('here.show')
Route.get('/closure', lambda: {'action': Route.currentRouteAction()})
Route.fallback(lambda: ('nothing here', 404))
""")
    http = client(project)
    old = http.get("/old", follow_redirects=False)
    assert old.status_code == 302 and old.headers["location"] == "/new"
    assert http.get("/older", follow_redirects=False).status_code == 301
    assert "<p>hi</p>" in http.get("/hello").text
    assert http.get("/here").json() == {"name": "here.show", "named": True, "has": True,
                                        "action": "app.Http.Controllers.HereController.HereController@show"}
    assert http.get("/closure").json() == {"action": None}
    fallback = http.get("/no/such/page")
    assert fallback.status_code == 404 and fallback.text == "nothing here"


def test_group_without_middleware_and_callback_groups():
    Route.router.reset()
    with Route.middleware("auth", "verified").group():
        with Route.withoutMiddleware("verified").group():
            Route.get("/a", lambda: "a")
    Route.group(prefix="b").group(lambda: Route.get("/c", lambda: "c"))
    first, second = Route.router.routes
    assert first.middlewares == ["auth"] and first.excludedMiddlewares == ["verified"]
    assert second.uri == "/b/c"

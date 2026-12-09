"""API resources and pagination: wrapping, conditional attributes, nested resources, Laravel's paginated
shape, JSON-encoded models and dates in responses, and make:resource."""

import datetime as dt

from starlette.testclient import TestClient

from piravel.foundation.application import Application


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def useProject(project, console):
    write(project, "config/database.py", "config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}\n")
    write(project, "database/__init__.py", "")
    write(project, "database/migrations/__init__.py", "")
    write(project, "app/Models/User.py", """
from snakeorm import Model
from snakeorm import HasMany

class User(Model):
    table = 'users'
    fillable = ['name', 'email', 'role']
    hidden = ['email']
    posts = HasMany('Post')
""")
    write(project, "app/Models/Post.py", """
from snakeorm import Model

class Post(Model):
    table = 'posts'
    fillable = ['title', 'user_id']
""")
    write(project, "app/Http/Resources/__init__.py", "")
    write(project, "app/Http/Resources/PostResource.py", """
from piravel import JsonResource

class PostResource(JsonResource):
    def toArray(this, request):
        return {'id': this.id, 'title': this.title}
""")
    write(project, "app/Http/Resources/UserResource.py", """
from piravel import JsonResource
from app.Http.Resources.PostResource import PostResource

class UserResource(JsonResource):
    def toArray(this, request):
        return {
            'id': this.id,
            'name': this.name,
            'secret': this.when(request.query('admin') == '1', 'shh'),
            'posts': PostResource.collection(this.whenLoaded('posts')),
            'posts_count': this.whenCounted('posts'),
            **this.mergeWhen(this.role == 'admin', {'role': this.role}),
            'joined': this.created_at,
        }

    def with_(this, request):
        return {'version': '1.0'}
""")
    write(project, "app/Http/Resources/UserCollection.py", """
from piravel import ResourceCollection

class UserCollection(ResourceCollection):
    def with_(this, request):
        return {'meta': {'generated_by': 'piravel'}}
""")
    write(project, "database/migrations/2026_01_01_000000_create_tables.py", """
from snakeorm import Migration, Schema

class CreateTables(Migration):
    def up(this):
        with Schema.create('users') as table:
            table.id()
            table.string('name')
            table.string('email')
            table.string('role').default('member')
            table.timestamps()
        with Schema.create('posts') as table:
            table.id()
            table.string('title')
            table.foreignId('user_id')
            table.timestamps()

    def down(this):
        Schema.dropIfExists('posts')
        Schema.dropIfExists('users')
""")
    write(project, "routes/api.py", """
from piravel import Route, response
from app.Models.User import User
from app.Http.Resources.UserResource import UserResource
from app.Http.Resources.UserCollection import UserCollection

Route.get('/users/{id}', lambda id: UserResource(User.with_('posts').find(int(id))))
Route.get('/users', lambda: UserResource.collection(User.orderBy('id').paginate(2)))
Route.get('/plain-users', lambda: UserCollection(User.orderBy('id').get()))
Route.get('/simple-users', lambda: UserResource.collection(User.orderBy('id').simplePaginate(2)))
Route.post('/users', lambda: UserResource(User.create({'name': 'New', 'email': 'new@example.com'})))
Route.get('/raw-model', lambda: User.find(1))
Route.get('/raw-page', lambda: User.orderBy('id').paginate(2))
Route.get('/dates', lambda: {'when': __import__('datetime').datetime(2026, 12, 9, 14, 30), 'users': User.orderBy('id').limit(1).get()})
Route.get('/accepted', lambda: UserResource(User.find(1)).additional({'meta': {'source': 'cache'}}).response().setStatusCode(202).header('X-Resource', 'user'))
Route.get('/json-helper', lambda: response().json({'model': User.find(1)}))
""")
    code, out, err = run(console, "migrate")
    assert code == 0, out + err
    Application(project).boot()
    from app.Models.Post import Post
    from app.Models.User import User

    ada = User.create({"name": "Ada", "email": "ada@example.com", "role": "admin"})
    User.create({"name": "Grace", "email": "grace@example.com"})
    User.create({"name": "Linus", "email": "linus@example.com"})
    Post.create({"title": "Engines", "user_id": ada.id})
    Post.create({"title": "Notes", "user_id": ada.id})
    return TestClient(Application(project).asgi())


def test_a_resource_wraps_filters_and_nests(project, console):
    client = useProject(project, console)

    body = client.get("/api/users/1").json()
    assert body["version"] == "1.0" and set(body) == {"data", "version"}
    user = body["data"]
    assert user["id"] == 1 and user["name"] == "Ada" and user["role"] == "admin"
    assert "secret" not in user and "posts_count" not in user and "email" not in user
    assert user["posts"] == [{"id": 1, "title": "Engines"}, {"id": 2, "title": "Notes"}]
    assert user["joined"].endswith("Z") or "T" in user["joined"]
    assert client.get("/api/users/1?admin=1").json()["data"]["secret"] == "shh"
    assert "role" not in client.get("/api/users/2").json()["data"]

    created = client.post("/api/users")
    assert created.status_code == 201 and created.json()["data"]["name"] == "New"

    accepted = client.get("/api/accepted")
    assert accepted.status_code == 202 and accepted.headers["x-resource"] == "user"
    assert accepted.json()["meta"] == {"source": "cache"} and accepted.json()["data"]["id"] == 1


def test_collections_paginate_in_laravels_shape(project, console):
    client = useProject(project, console)

    page = client.get("/api/users?page=2").json()
    assert [user["name"] for user in page["data"]] == ["Linus"]
    assert page["links"] == {"first": "http://testserver/api/users?page=1", "last": "http://testserver/api/users?page=2",
                             "prev": "http://testserver/api/users?page=1", "next": None}
    meta = page["meta"]
    assert meta["current_page"] == 2 and meta["last_page"] == 2 and meta["per_page"] == 2 and meta["total"] == 3
    assert meta["from"] == 3 and meta["to"] == 3 and meta["path"] == "http://testserver/api/users" and isinstance(meta["links"], list)

    first = client.get("/api/users").json()
    assert [user["name"] for user in first["data"]] == ["Ada", "Grace"] and first["links"]["next"] == "http://testserver/api/users?page=2"
    assert "posts" not in first["data"][0]

    simple = client.get("/api/simple-users").json()
    assert len(simple["data"]) == 2 and "last" not in simple["links"] and "total" not in simple["meta"]

    plain = client.get("/api/plain-users").json()
    assert plain["meta"] == {"generated_by": "piravel"} and [user["name"] for user in plain["data"]] == ["Ada", "Grace", "Linus"]
    assert "email" not in plain["data"][0]

    raw = client.get("/api/raw-page").json()
    assert raw["total"] == 3 and raw["current_page"] == 1 and raw["path"] == "http://testserver/api/raw-page"


def test_models_and_dates_become_json(project, console):
    client = useProject(project, console)

    model = client.get("/api/raw-model").json()
    assert model["name"] == "Ada" and "email" not in model
    dated = client.get("/api/dates").json()
    assert dated["when"] == "2026-12-09T14:30:00" and dated["users"][0]["name"] == "Ada"
    assert client.get("/api/json-helper").json()["model"]["name"] == "Ada"

    from piravel import JsonResource, MissingValue
    from piravel.http.resources import jsonable

    class Plain(JsonResource):
        pass

    assert Plain({"a": 1}).toPayload() == {"data": {"a": 1}}
    Plain.withoutWrapping()
    try:
        assert Plain({"a": 1}).toPayload() == {"a": 1}
    finally:
        JsonResource.resetWrapping()
    assert jsonable({"skip": MissingValue(), "keep": dt.date(2026, 1, 2), "items": {1, 2}}) == {"keep": "2026-01-02", "items": [1, 2]}


def test_make_resource_generates_working_classes(project, console):
    code, out, err = run(console, "make:resource", "User")
    assert code == 0, out + err
    resource = (project / "app" / "Http" / "Resources" / "UserResource.py").read_text(encoding="utf-8")
    assert "class UserResource(JsonResource):" in resource
    code, out, err = run(console, "make:resource", "User", "--collection")
    assert code == 0, out + err
    collection = (project / "app" / "Http" / "Resources" / "UserCollection.py").read_text(encoding="utf-8")
    assert "class UserCollection(ResourceCollection):" in collection
    namespace = {}
    exec(compile(collection, "UserCollection.py", "exec"), namespace)
    assert namespace["UserCollection"]([]).toPayload() == {"data": []}

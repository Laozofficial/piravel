"""The database layer end to end: migrate, seed, models in controllers, route model binding."""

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


def prepare(project):
    write(project, "config/database.py", """
config = {
    'default': 'sqlite',
    'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}},
}
""")
    write(project, "database/__init__.py", "")
    write(project, "database/seeders/__init__.py", "")
    write(project, "database/migrations/2024_01_01_000000_create_posts_table.py", """
from snakeorm import Migration
from snakeorm.schema import id, string, text, boolean, timestamps, softDeletes

class CreatePostsTable(Migration):
    create = 'posts'
    columns = {
        'id': id(),
        'title': string(),
        'body': text().nullable(),
        'published': boolean().default(False),
        'timestamps': timestamps(),
        'deleted_at': softDeletes(),
    }
""")
    write(project, "app/Models/Post.py", """
from snakeorm import Model, SoftDeletes, Scope

class Post(Model, SoftDeletes):
    fillable = ['title', 'body', 'published']
    casts = {'published': 'bool'}

    live = Scope(lambda query: query.where('published', True))
""")
    write(project, "app/Models/__init__.py", "from .Post import Post\n")
    write(project, "database/seeders/DatabaseSeeder.py", """
from snakeorm import Seeder
from app.Models import Post

class DatabaseSeeder(Seeder):
    def run(this):
        Post.create({'title': 'First', 'body': 'one', 'published': True})
        Post.create({'title': 'Second', 'body': 'two'})
""")
    write(project, "app/Http/Controllers/PostController.py", """
from piravel import ctx
from app.Http.Controllers.Controller import Controller
from app.Models import Post

class PostController(Controller):
    def index(this):
        return Post.live().get().toDict()

    def show(this, post: Post):
        return post.toDict()

    def store(this, request: ctx.Request):
        return Post.create(request.only('title', 'body')).toDict(), 201

    def destroy(this, post: Post):
        return {'deleted': post.delete(), 'left': Post.count()}
""")
    write(project, "routes/api.py", """
from piravel import Route
from app.Http.Controllers.PostController import PostController

Route.apiResource('posts', PostController)
Route.get('/raw/{post}', lambda post: {'raw': post})
""")


def test_migrate_seed_and_query_through_routes(project, console):
    prepare(project)

    code, out, err = run(console, "migrate", "--seed")
    assert code == 0, err
    assert "Migrated:  2024_01_01_000000_create_posts_table" in out
    assert "Seeded:  DatabaseSeeder" in out
    assert (project / "database" / "database.sqlite").exists()

    code, out, _ = run(console, "migrate:status")
    assert code == 0 and "[1] Ran" in out

    http = TestClient(Application(project).asgi())
    assert [post["title"] for post in http.get("/api/posts").json()] == ["First"]
    assert http.get("/api/posts/2").json()["title"] == "Second"
    assert http.get("/api/posts/2").json()["published"] is False
    assert http.get("/api/raw/2").json() == {"raw": "2"}, "no type hint, no binding"

    missing = http.get("/api/posts/99", headers={"Accept": "application/json"})
    assert missing.status_code == 404
    assert "Post" in missing.json()["message"]

    created = http.post("/api/posts", json={"title": "Third", "body": "x", "published": True})
    assert created.status_code == 201 and created.json()["id"] == 3
    assert "published" not in created.json(), "only() kept title and body; the default shows on a fresh read"
    assert http.get("/api/posts/3").json()["published"] is False

    assert http.delete("/api/posts/3").json() == {"deleted": True, "left": 2}

    code, out, _ = run(console, "migrate:rollback")
    assert code == 0 and "Rolled back:  2024_01_01_000000_create_posts_table" in out
    code, out, _ = run(console, "migrate:fresh", "--seed")
    assert code == 0 and "Dropped all tables successfully." in out and "Seeded:" in out
    assert http.get("/api/posts/1").json()["title"] == "First"


def test_make_seeder_and_db_seed_class_option(project, console):
    prepare(project)
    run(console, "migrate")
    code, out, _ = run(console, "make:seeder", "Post")
    assert code == 0 and (project / "database/seeders/PostSeeder.py").exists(), out
    assert "class PostSeeder(Seeder):" in (project / "database/seeders/PostSeeder.py").read_text()
    write(project, "database/seeders/PostSeeder.py", """
from snakeorm import Seeder
from app.Models import Post

class PostSeeder(Seeder):
    def run(this):
        Post.create({'title': 'Seeded'})
""")
    code, out, err = run(console, "db:seed", "--class=PostSeeder")
    assert code == 0, err
    assert "Seeded:  PostSeeder" in out

    code, _, err = run(console, "db:seed", "--class=Nope")
    assert code == 1 and "make:seeder Nope" in err

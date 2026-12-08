import re


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def test_make_controller_variants(project, console):
    code, out, _ = run(console, "make:controller", "PostController", "--api")
    assert code == 0 and "created successfully" in out
    source = (project / "app/controllers/PostController.py").read_text()
    assert "class PostController(Controller):" in source
    assert "def store(this, request: ctx.Request):" in source
    assert "def show(this, request: ctx.Request, post):" in source
    assert "def create(" not in source
    assert "from .PostController import PostController" in (project / "app/controllers/__init__.py").read_text()

    code, out, _ = run(console, "make:controller", "Photo", "--resource")
    assert code == 0
    assert (project / "app/controllers/PhotoController.py").exists()
    assert "view('photos.index')" in (project / "app/controllers/PhotoController.py").read_text()

    code, _, err = run(console, "make:controller", "PostController")
    assert code == 1 and "already exists" in err


def test_make_model_with_all(project, console):
    code, out, _ = run(console, "make:model", "Post", "--all")
    assert code == 0, out
    assert "class Post(Model):" in (project / "app/models/Post.py").read_text()
    migrations = list((project / "database/migrations").glob("*_create_posts_table.py"))
    assert len(migrations) == 1
    assert re.match(r"\d{4}_\d{2}_\d{2}_\d{6}_create_posts_table\.py", migrations[0].name)
    migration = migrations[0].read_text()
    assert "class CreatePostsTable(Migration):" in migration and "create = 'posts'" in migration
    policy = (project / "app/policies/PostPolicy.py").read_text()
    assert "def update(this, user: User, post: Post):" in policy
    assert (project / "app/controllers/PostController.py").exists()
    assert (project / "app/requests/StorePostRequest.py").exists()
    assert (project / "app/requests/UpdatePostRequest.py").exists()


def test_make_migration_infers_the_table(project, console):
    run(console, "make:migration", "add_slug_to_posts_table")
    source = next((project / "database/migrations").glob("*_add_slug_to_posts_table.py")).read_text()
    assert "class AddSlugToPostsTable(Migration):" in source
    assert "with Schema.table('posts') as table:" in source

    code, _, err = run(console, "make:migration", "Bad Name")
    assert code == 1 and "snake_case" in err


def test_other_generators(project, console):
    assert run(console, "make:resource", "Post")[0] == 0
    assert (project / "app/resources/PostResource.py").exists()
    assert run(console, "make:middleware", "EnsureTokenIsValid")[0] == 0
    assert "def handle(this, request: ctx.Request, next):" in (project / "app/middleware/EnsureTokenIsValid.py").read_text()
    code, out, _ = run(console, "make:command", "SendEmails")
    assert code == 0 and "app:send-emails" in out
    assert "signature = 'app:send-emails'" in (project / "app/console/commands/SendEmailsCommand.py").read_text()
    assert run(console, "make:view", "posts.index")[0] == 0
    assert (project / "resources/views/posts/index.blade.html").exists()


def test_route_list(project, console):
    (project / "routes/api.py").write_text("from piravel import Route\nRoute.get('/ping', lambda: 1).name('ping')\n")
    code, out, _ = run(console, "route:list")
    assert code == 0
    assert "/api/ping" in out and "ping" in out and "Closure" in out

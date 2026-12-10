import re


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def test_make_controller_variants(project, console):
    code, out, _ = run(console, "make:controller", "PostController", "--api")
    assert code == 0 and "created successfully" in out
    source = (project / "app/Http/Controllers/PostController.py").read_text()
    assert "class PostController(Controller):" in source
    assert "from app.Http.Controllers.Controller import Controller" in source
    assert "def store(this, request: ctx.Request):" in source
    assert "def show(this, request: ctx.Request, post):" in source
    assert "def create(" not in source
    assert "from .PostController import PostController" in (project / "app/Http/Controllers/__init__.py").read_text()

    code, out, _ = run(console, "make:controller", "Photo", "--resource")
    assert code == 0
    assert (project / "app/Http/Controllers/PhotoController.py").exists()
    assert "view('photos.index')" in (project / "app/Http/Controllers/PhotoController.py").read_text()

    code, _, err = run(console, "make:controller", "PostController")
    assert code == 1 and "already exists" in err

    code, out, _ = run(console, "make:controller", "Api/PingController", "--api")
    assert code == 0, out
    assert (project / "app/Http/Controllers/Api/PingController.py").exists()
    assert (project / "app/Http/Controllers/Api/__init__.py").exists()
    assert "from .PingController import PingController" in (project / "app/Http/Controllers/Api/__init__.py").read_text()


def test_make_model_with_all(project, console):
    code, out, _ = run(console, "make:model", "Post", "--all")
    assert code == 0, out
    assert "class Post(HasFactory, Model):" in (project / "app/Models/Post.py").read_text()
    assert (project / "database/factories/PostFactory.py").exists() and (project / "database/seeders/PostSeeder.py").exists()
    migrations = list((project / "database/migrations").glob("*_create_posts_table.py"))
    assert len(migrations) == 1
    assert re.match(r"\d{4}_\d{2}_\d{2}_\d{6}_create_posts_table\.py", migrations[0].name)
    migration = migrations[0].read_text()
    assert "class CreatePostsTable(Migration):" in migration and "with Schema.create('posts') as table:" in migration
    assert "Schema.dropIfExists('posts')" in migration
    policy = (project / "app/Policies/PostPolicy.py").read_text()
    assert "def update(this, user: User, post: Post):" in policy
    assert (project / "app/Http/Controllers/PostController.py").exists()
    assert (project / "app/Http/Requests/StorePostRequest.py").exists()
    assert (project / "app/Http/Requests/UpdatePostRequest.py").exists()


def test_make_migration_infers_the_table(project, console):
    run(console, "make:migration", "add_slug_to_posts_table")
    source = next((project / "database/migrations").glob("*_add_slug_to_posts_table.py")).read_text()
    assert "class AddSlugToPostsTable(Migration):" in source
    assert "with Schema.table('posts') as table:" in source

    code, _, err = run(console, "make:migration", "Bad Name")
    assert code == 1 and "snake_case" in err


def test_other_generators(project, console):
    assert run(console, "make:resource", "Post")[0] == 0
    assert (project / "app/Http/Resources/PostResource.py").exists()
    assert run(console, "make:middleware", "EnsureTokenIsValid")[0] == 0
    assert "def handle(this, request: ctx.Request, next):" in (project / "app/Http/Middleware/EnsureTokenIsValid.py").read_text()
    code, out, _ = run(console, "make:command", "SendEmails")
    assert code == 0 and "app:send-emails" in out
    assert "signature = 'app:send-emails'" in (project / "app/Console/Commands/SendEmailsCommand.py").read_text()
    assert run(console, "make:view", "posts.index")[0] == 0
    assert (project / "resources/views/posts/index.fang.html").exists()


def test_route_list(project, console):
    (project / "routes/api.py").write_text("from venom import Route\nRoute.get('/ping', lambda: 1).name('ping')\n")
    code, out, _ = run(console, "route:list")
    assert code == 0
    assert "/api/ping" in out and "ping" in out and "Closure" in out

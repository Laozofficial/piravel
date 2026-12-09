"""Decorated routes and closure commands, and the WSGI side of the app that Apache and shared hosts run."""

import io
import sys
from wsgiref.util import setup_testing_defaults

from piravel.foundation.application import Application
from piravel.foundation.wsgi import basePathFor, cgiEnvironment


ROUTES = '''
from piravel import Route


@Route.get('/')
def welcome():
    return 'home page'


@Route.get('/posts/{post}').name('posts.show')
def showPost(post):
    return {'post': post}


@Route.post('/echo')
def echo(request):
    return {'title': request.input('title')}
'''


def makeApp(project):
    (project / "routes" / "web.py").write_text(ROUTES, encoding="utf-8")
    return Application(project)


def callWsgi(application, method="GET", path="/", body=b"", contentType=""):
    environ = {}
    setup_testing_defaults(environ)
    environ.update({"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "",
                    "wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body)),
                    "wsgi.errors": sys.stderr})
    if contentType:
        environ["CONTENT_TYPE"] = contentType
    captured = {}

    def startResponse(status, headers, excInfo=None):
        captured["status"] = status
        captured["headers"] = dict(headers)

    chunks = application(environ, startResponse)
    content = b"".join(chunks)
    if hasattr(chunks, "close"):
        chunks.close()
    return captured["status"], content


def test_a_decorated_function_is_the_routes_action(project):
    app = makeApp(project)
    wsgi = app.wsgi()
    status, content = callWsgi(wsgi, path="/")
    assert status.startswith("200") and content == b"home page"


def test_the_decorator_keeps_name_and_parameters(project):
    from piravel import Route

    app = makeApp(project)
    wsgi = app.wsgi()
    assert Route.router.byName("posts.show").uri == "/posts/{post}"
    status, content = callWsgi(wsgi, path="/posts/7")
    assert status.startswith("200") and b'"post":"7"' in content.replace(b" ", b"")


def test_wsgi_reads_a_posted_body(project):
    wsgi = makeApp(project).wsgi()
    status, content = callWsgi(wsgi, "POST", "/echo", b"title=Hello", "application/x-www-form-urlencoded")
    assert status.startswith("200") and b"Hello" in content


def test_cgi_paths_are_rebuilt_from_the_request_uri():
    assert basePathFor("/index.cgi") == ""
    assert basePathFor("/public/index.cgi") == ""
    assert basePathFor("/blog/public/index.cgi") == "/blog"
    fixed = cgiEnvironment({"REQUEST_URI": "/blog/posts/1?page=2", "SCRIPT_NAME": "/blog/public/index.cgi",
                            "PATH_INFO": ""})
    assert fixed["PATH_INFO"] == "/posts/1" and fixed["SCRIPT_NAME"] == "/blog"
    assert cgiEnvironment({"REQUEST_URI": "/", "SCRIPT_NAME": "/index.cgi"})["PATH_INFO"] == "/"


def test_artisan_command_works_as_a_decorator():
    from piravel import Artisan

    Artisan.reset()

    @Artisan.command('greet {name}')
    def greet(command, name):
        command.info(f'Hello {name}')

    assert greet.__name__ == 'greet'
    assert [commandClass.signature for commandClass in Artisan.closures] == ['greet {name}']
    Artisan.reset()


def test_install_apache_writes_the_cgi_script_and_htaccess_files(project, console):
    app, stdout, _stderr = console
    assert app.run(["install:apache", "--root", "--python=/home/site/app/.venv/bin/python"]) == 0
    script = (project / "public" / "index.cgi").read_text(encoding="utf-8")
    assert script.startswith("#!/home/site/app/.venv/bin/python\n")
    assert "runCgi(application)" in script
    assert "RewriteRule ^ index.cgi [L]" in (project / "public" / ".htaccess").read_text(encoding="utf-8")
    assert "public/$1" in (project / ".htaccess").read_text(encoding="utf-8")
    # A second run keeps what is there
    assert app.run(["install:apache"]) == 0
    assert "already exists" in stdout.getvalue()


def test_model_dates_are_carbon_in_the_app_timezone_and_follow_test_now(project):
    from snakeorm import Model, Schema

    from piravel.support.carbon import Carbon

    Application(project).boot()
    with Schema.create("notes") as table:
        table.id()
        table.string("title")
        table.timestamps()

    class Note(Model):
        fillable = ["title"]

    Carbon.setTestNow(Carbon.parse("2026-01-15 10:00:00"))
    try:
        note = Note.create({"title": "Hello"})
        fresh = Note.find(note.id)
        assert isinstance(fresh.created_at, Carbon)
        assert fresh.created_at.toDateTimeString() == "2026-01-15 10:00:00"
        Carbon.setTestNow(Carbon.parse("2026-01-15 12:00:00"))
        assert fresh.created_at.diffForHumans() == "2 hours ago"
    finally:
        Carbon.setTestNow(None)


def test_form_and_query_input_follow_php_rules():
    from piravel.http.request import Request

    body = b"published=0&published=1&tags[]=a&tags[]=b&user[name]=Ada&user[role]=admin"
    scope = {"type": "http", "method": "POST", "path": "/", "query_string": b"sort=old&sort=new&ids[]=1&ids[]=2",
             "headers": [(b"content-type", b"application/x-www-form-urlencoded")]}
    request = Request(scope, body)
    assert request.input("published") == "1"
    assert request.input("tags") == ["a", "b"]
    assert request.input("user") == {"name": "Ada", "role": "admin"}
    assert request.query("sort") == "new" and request.query("ids") == ["1", "2"]

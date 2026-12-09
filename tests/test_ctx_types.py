"""Every ctx type can be injected into an action, and reaches the same object as its facade."""

from starlette.testclient import TestClient

from venom.foundation.application import Application

ROUTES = """
from venom import Route, ctx, DB, Cache, Log, Event, Queue, Mail, Storage


@Route.get('/params/{post}/{page}')
def params(params: ctx.Params, post, page):
    return {'post': params.get('post'), 'page': params.integer('page'), 'all': params.all(),
            'has': params.has('post'), 'missing': params.get('nope', 'default')}


@Route.post('/files')
def files(files: ctx.Files):
    avatar = files.get('avatar')
    return {'has': files.has('avatar'), 'missing': files.has('cover'), 'names': list(files.all()),
            'name': avatar.getClientOriginalName() if avatar else None}


@Route.get('/view')
def views(views: ctx.View):
    views.share('sharedName', 'Shared')
    return {'exists': views.exists('welcome'), 'missing': views.exists('nope'),
            'html': views.first(['nope', 'welcome'], {'appName': 'Hi', 'message': 'there'}).render()}


@Route.post('/validate')
def validate(validators: ctx.Validator, request: ctx.Request):
    checker = validators.make(request.all(), {'email': 'required|email'})
    return {'fails': checker.fails()}


@Route.post('/validate-or-fail')
def validateOrFail(validators: ctx.Validator, request: ctx.Request):
    return validators.validate(request.all(), {'email': 'required|email'})


def urls(urls: ctx.Url):
    return {'to': urls.to('/posts'), 'route': urls.route('urls'), 'asset': urls.asset('css/app.css'),
            'current': urls.current(), 'full': urls.full(), 'root': urls.root(),
            'previous': urls.previous('/home')}


Route.get('/urls', urls).name('urls')


@Route.get('/facades')
def facades(db: ctx.Db, cache: ctx.Cache, log: ctx.Log, events: ctx.Events, queue: ctx.Queue,
            mail: ctx.Mail, storage: ctx.Storage):
    return {'same': [db is DB, cache is Cache, log is Log, events is Event, queue is Queue,
                     mail is Mail, storage is Storage]}
"""


def client(project) -> TestClient:
    (project / "routes/web.py").write_text("", encoding="utf-8")
    (project / "routes/api.py").write_text(ROUTES, encoding="utf-8")
    return TestClient(Application(project).asgi())


def test_params_are_injected(project):
    body = client(project).get("/api/params/7/3").json()
    assert body == {"post": "7", "page": 3, "all": {"post": "7", "page": "3"}, "has": True, "missing": "default"}


def test_files_are_injected(project):
    body = client(project).post("/api/files", files={"avatar": ("ada.png", b"png", "image/png")}).json()
    assert body == {"has": True, "missing": False, "names": ["avatar"], "name": "ada.png"}


def test_the_view_factory_is_injected(project):
    body = client(project).get("/api/view").json()
    assert body["exists"] is True and body["missing"] is False
    assert body["html"] == "<h1>Hi</h1><p>there</p>"


def test_the_validator_factory_is_injected(project):
    app = client(project)
    assert app.post("/api/validate", json={"email": "nope"}).json() == {"fails": True}
    assert app.post("/api/validate", json={"email": "ada@example.com"}).json() == {"fails": False}
    assert app.post("/api/validate-or-fail", json={"email": "ada@example.com"}).json() == {"email": "ada@example.com"}
    failed = app.post("/api/validate-or-fail", json={"email": "nope"}, headers={"Accept": "application/json"})
    assert failed.status_code == 422 and "email" in failed.json()["errors"]


def test_the_url_generator_is_injected(project):
    body = client(project).get("/api/urls?page=2", headers={"referer": "http://testserver/before"}).json()
    assert body["to"] == "http://localhost/posts"
    assert body["route"].endswith("/api/urls")
    assert body["asset"] == "http://localhost/css/app.css"
    assert body["current"] == "http://testserver/api/urls"
    assert body["full"] == "http://testserver/api/urls?page=2"
    assert body["root"] == "http://testserver"
    assert body["previous"] == "http://testserver/before"


def test_the_facade_types_are_the_facades(project):
    assert client(project).get("/api/facades").json() == {"same": [True] * 7}


def test_no_ctx_type_is_left_unimplemented():
    from venom import ctx

    pending = [name for name in ctx.__all__ if name not in ("Context", "Request")
               and not getattr(ctx, name).resolvable()]
    assert pending == []

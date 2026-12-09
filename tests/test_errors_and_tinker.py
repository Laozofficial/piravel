"""The error page that teaches, its JSON twin, the plain production page, and piravel tinker."""

from starlette.testclient import TestClient

from piravel.foundation.application import Application
from piravel.foundation.errors import Solutions, errorPayload


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


ROUTES = """
from piravel import Route
from snakeorm import DB

def missingTable():
    return DB.table('posts').get()

def custom():
    from app.Errors import PaymentDeclined
    raise PaymentDeclined('Card ending 4242 was declined')

def plain():
    raise ValueError('<script>alert(1)</script>')

Route.get('/missing-table', missingTable)
Route.get('/custom', custom)
Route.get('/plain', plain)
"""

ERRORS = """
class PaymentDeclined(Exception):
    title = 'The payment was declined'
    explanation = 'The card issuer refused the charge.'
    solution = 'Ask for another card.'
"""


def useProject(project):
    write(project, "config/database.py", "config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}\n")
    write(project, "database/__init__.py", "")
    write(project, "routes/web.py", ROUTES)
    write(project, "app/Errors.py", ERRORS)
    return TestClient(Application(project).asgi(), raise_server_exceptions=False)


def test_debug_page_explains_the_error_and_shows_the_users_code(project):
    client = useProject(project)

    page = client.get("/missing-table")
    assert page.status_code == 500 and page.headers["content-type"].startswith("text/html")
    text = page.text
    assert "The table does not exist yet" in text and "piravel migrate" in text and "How to fix it:" in text
    assert "routes/web.py" in text and "return DB.table(&#x27;posts&#x27;).get()" in text
    assert "framework frame" in text and "APP_DEBUG is on" in text

    custom = client.get("/custom").text
    assert "The payment was declined" in custom and "Ask for another card." in custom

    escaped = client.get("/plain").text
    assert "<script>alert(1)</script>" not in escaped and "&lt;script&gt;alert(1)&lt;/script&gt;" in escaped

    json = client.get("/missing-table", headers={"Accept": "application/json"}).json()
    assert json["exception"] == "snakeorm.exceptions.QueryException" and json["solution"]["command"] == "piravel migrate"
    assert json["file"] == "routes/web.py" and any(frame["application"] for frame in json["trace"])
    withCookie = client.get("/plain", headers={"Cookie": "secret=1", "Authorization": "Bearer abc"}).text
    assert "secret=1" not in withCookie and "Bearer abc" not in withCookie and "(hidden)" in withCookie


def test_production_shows_a_plain_page(project, monkeypatch):
    write(project, ".env", "APP_NAME=Testbed\nAPP_ENV=production\nAPP_DEBUG=false\nAPP_KEY=base64:dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleTEyMzQ=\n")
    client = useProject(project)
    page = client.get("/missing-table")
    assert page.status_code == 500 and "posts" not in page.text and "Server Error" in page.text
    assert client.get("/missing-table", headers={"Accept": "application/json"}).json() == {"message": "Server Error"}


def test_solutions_can_be_registered_and_payloads_built():
    class Teapot(Exception):
        pass

    Solutions.register(lambda error: isinstance(error, Teapot), "Short and stout.", "Tip it over and pour.", title="A teapot")
    try:
        raise Teapot("I am a teapot")
    except Teapot as error:
        payload = errorPayload(error)
    assert payload["solution"] == {"title": "A teapot", "explanation": "Short and stout.", "fix": "Tip it over and pour.", "command": None, "docs": None}
    assert payload["message"] == "I am a teapot"


def test_tinker_runs_code_inside_the_application(project, console):
    write(project, "config/database.py", "config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}\n")
    write(project, "app/Models/Note.py", "from snakeorm import Model\n\nclass Note(Model):\n    table = 'notes'\n    fillable = ['body']\n")
    code, out, err = run(console, "tinker", "--execute=Str.slug('Hello Tinker')")
    assert code == 0, out + err
    assert "'hello-tinker'" in out
    code, out, err = run(console, "tinker", "--execute=print(Note.__name__, config('app.name'))")
    assert code == 0 and "Note Testbed" in out
    code, out, err = run(console, "tinker", "--execute=Note.query().count()")
    assert code == 1 and "QueryException" in out + err and "piravel migrate" in out + err

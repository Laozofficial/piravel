"""withExceptions: report and render callbacks matched by annotation, dontReport, stopIgnoring,
levels, context, throttling, respond, dontFlash, and report()/report_if/report_unless/rescue."""

from starlette.testclient import TestClient

from venom import Lottery, Log, abort, report, report_if, report_unless, rescue
from venom.cache.limiter import Limit
from venom.foundation.application import Application


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


ERRORS = """
class PaymentDeclined(Exception):
    pass


class Ignored(Exception):
    pass


class DatabaseDown(Exception):
    pass


class SelfRendering(Exception):
    def render(this, request):
        return ('rendered by the exception', 418)

    def report(this):
        reported.append('self')


reported = []
"""

ROUTES = """
from venom import Route, abort
from app.errors import DatabaseDown, Ignored, PaymentDeclined, SelfRendering


def declined():
    raise PaymentDeclined('card declined')


def ignored():
    raise Ignored('quiet')


def database():
    raise DatabaseDown('db is down')


def selfRendering():
    raise SelfRendering()


Route.get('/declined', declined)
Route.get('/ignored', ignored)
Route.get('/database', database)
Route.get('/self', selfRendering)
Route.get('/missing', lambda: abort(404))
"""


def loadErrors(project):
    """Boot once so the project is importable (and another test's app package is forgotten)."""
    write(project, "app/errors.py", ERRORS)
    Application(project).boot()
    import app.errors

    return app.errors


def configured(project, configure):
    write(project, "app/errors.py", ERRORS)
    write(project, "routes/web.py", ROUTES)
    application = Application.configure(project).withExceptions(configure).create()
    http = TestClient(application.asgi(), raise_server_exceptions=False)
    return application, http


def test_render_and_report_callbacks_match_by_annotation(project):
    errors = loadErrors(project)
    PaymentDeclined, reported = errors.PaymentDeclined, errors.reported

    seen = []

    def renderDeclined(error: PaymentDeclined, request):
        return {"message": str(error)}, 402

    def reportDeclined(error: PaymentDeclined):
        seen.append(("declined", str(error)))
        return False

    def reportEverything(error):
        seen.append(("any", type(error).__name__))

    def configure(exceptions):
        exceptions.render(renderDeclined)
        exceptions.report(reportDeclined)
        exceptions.report(reportEverything)

    application, http = configured(project, configure)
    fake = Log.fake()
    response = http.get("/declined")
    assert response.status_code == 402 and response.json() == {"message": "card declined"}
    assert seen == [("declined", "card declined")]
    fake.assertNothingLogged()

    selfRendered = http.get("/self")
    assert selfRendered.status_code == 418 and selfRendered.text == "rendered by the exception"
    assert reported == ["self"]

    assert http.get("/database").status_code == 500
    assert seen[-1] == ("any", "DatabaseDown")
    fake.assertLogged("error", lambda record: "db is down" in record.message)


def test_dont_report_levels_context_respond_and_stop_ignoring(project):
    errors = loadErrors(project)
    DatabaseDown, Ignored = errors.DatabaseDown, errors.Ignored

    from venom.http.exceptions import HttpException

    def configure(exceptions):
        exceptions.dontReport([Ignored])
        exceptions.level(DatabaseDown, "critical")
        exceptions.context(lambda error: {"tenant": 7})
        exceptions.respond(lambda response, error, request: _tag(response))

    application, http = configured(project, configure)
    fake = Log.fake()
    assert http.get("/ignored").status_code == 500
    fake.assertNothingLogged()

    database = http.get("/database")
    assert database.status_code == 500 and database.headers["x-handled"] == "yes"
    critical = fake.logged("critical")
    assert len(critical) == 1 and critical[0].context["tenant"] == 7

    missing = http.get("/missing")
    assert missing.status_code == 404 and missing.headers["x-handled"] == "yes"
    assert not fake.logged("error")
    application.exceptions.stopIgnoring(HttpException)
    http.get("/missing")
    assert fake.logged("error", lambda record: "Not Found" in record.message)


def _tag(response):
    response.headers["X-Handled"] = "yes"
    return response


def test_throttle_with_a_limit_and_a_lottery(project):
    errors = loadErrors(project)
    DatabaseDown, PaymentDeclined = errors.DatabaseDown, errors.PaymentDeclined

    def throttle(error):
        if isinstance(error, DatabaseDown):
            return Limit.perMinute(1)
        if isinstance(error, PaymentDeclined):
            return Lottery.odds(0, 1)
        return None

    application, http = configured(project, lambda exceptions: exceptions.throttle(throttle))
    fake = Log.fake()
    http.get("/database")
    http.get("/database")
    http.get("/declined")
    assert len(fake.logged("error", lambda record: "DatabaseDown" in record.message)) == 1
    assert not fake.logged("error", lambda record: "PaymentDeclined" in record.message)


def test_report_helpers_go_through_the_handler(project):
    errors = loadErrors(project)
    Ignored = errors.Ignored

    application, _http = configured(project, lambda exceptions: exceptions.dontReport(Ignored))
    application.boot()
    fake = Log.fake()
    report(Ignored("hidden"))
    report(ValueError("shown"))
    report_if(True, ValueError("when true"))
    report_if(False, ValueError("when false"))
    report_unless(False, ValueError("unless false"))
    report_unless(lambda: True, ValueError("unless true"))
    assert rescue(lambda: 1 / 0, lambda error: "rescued") == "rescued"
    assert rescue(lambda: abort(500), "fallback", report=False) == "fallback"
    messages = [record.message for record in fake.records()]
    assert messages == ["ValueError: shown", "ValueError: when true", "ValueError: unless false",
                        "ZeroDivisionError: division by zero"]


def test_dont_flash_keeps_input_out_of_the_session(project):
    from venom.auth.errors import _flashableInput

    application = Application.configure(project).withExceptions(
        lambda exceptions: exceptions.dontFlash(["card_number"])).create()
    application.boot()

    class FakeRequest:
        @staticmethod
        def all():
            return {"name": "Ada", "card_number": "4242", "password": "secret"}

    assert _flashableInput(FakeRequest()) == {"name": "Ada"}

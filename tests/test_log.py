"""Logging: channels, stacks, context, Log.fake and the kernel reporting exceptions."""

import json

from starlette.testclient import TestClient

from piravel.foundation.application import Application


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def client(project, **options):
    options.setdefault("raise_server_exceptions", False)
    return TestClient(Application(project).asgi(), **options)


def test_channels_write_laravel_shaped_lines(project, capsys):
    write(project, "config/logging.py", """
config = {
    'default': 'stack',
    'channels': {
        'stack': {'driver': 'stack', 'channels': ['single', 'stderr']},
        'single': {'driver': 'single', 'path': 'storage/logs/app.log', 'level': 'debug'},
        'daily': {'driver': 'daily', 'path': 'storage/logs/daily.log', 'days': 3},
        'stderr': {'driver': 'stderr', 'level': 'error'},
        'quiet': {'driver': 'null'},
        'memory': {'driver': 'array'},
    },
}
""")
    write(project, "routes/web.py", """
from piravel import Log, Route

def go(request):
    Log.info('User signed in', {'id': 7})
    Log.error('Payment failed', {'order': 9})
    Log.channel('daily').warning('Disk at 90%')
    Log.channel('quiet').emergency('nobody hears this')
    Log.withContext({'request_id': 'abc'}).debug('traced')
    Log.stack(['single', 'memory']).notice('both')
    Log.channel('memory').info('kept')
    records = Log.channel('memory').getLogger().records
    return {'memory': [[record.level, record.message] for record in records]}

Route.get('/go', go)
""")
    assert client(project).get("/go").json() == {"memory": [["notice", "both"], ["info", "kept"]]}
    single = (project / "storage/logs/app.log").read_text(encoding="utf-8")
    assert "] testing.INFO: User signed in {\"id\": 7}" in single
    assert "] testing.ERROR: Payment failed {\"order\": 9}" in single
    assert "testing.DEBUG: traced {\"request_id\": \"abc\"}" in single
    assert "testing.NOTICE: both" in single
    assert "nobody hears this" not in single
    assert list((project / "storage/logs").glob("daily-*.log"))
    assert "Disk at 90%" in list((project / "storage/logs").glob("daily-*.log"))[0].read_text(encoding="utf-8")
    captured = capsys.readouterr()
    assert "Payment failed" in captured.err and "User signed in" not in captured.err


def test_a_project_without_logging_config_still_logs_to_storage(project):
    write(project, "routes/web.py", """
from piravel import Log, Route
Route.get('/go', lambda: Log.info('default channel') or 'ok')
""")
    assert client(project).get("/go").text == "ok"
    assert "default channel" in (project / "storage/logs/piravel.log").read_text(encoding="utf-8")


def test_unhandled_exceptions_are_reported_to_the_log(project):
    write(project, "routes/web.py", """
from piravel import Route

def boom():
    raise RuntimeError('kaboom')

Route.get('/boom', boom)
""")
    response = client(project).get("/boom")
    assert response.status_code == 500
    log = (project / "storage/logs/piravel.log").read_text(encoding="utf-8")
    assert "testing.ERROR: RuntimeError: kaboom" in log
    assert "Traceback" in log and "/boom" in log


def test_custom_drivers_extend_and_fake_asserts(project):
    write(project, "config/logging.py", """
config = {
    'default': 'papertrail',
    'channels': {
        'papertrail': {'driver': 'paper', 'endpoint': 'logs.example.test'},
        'custom': {'driver': 'custom', 'via': 'app.Logging.shout'},
    },
}
""")
    write(project, "app/Logging.py", """
SHOUTED = []

def shout(config):
    return lambda record: SHOUTED.append(record.message.upper())
""")
    write(project, "routes/web.py", """
from piravel import Log, Route
from piravel.log import Channel
from app.Logging import SHOUTED

class PaperChannel(Channel):
    def __init__(this, config):
        super().__init__('papertrail', config)
        this.lines = []

    def write(this, record):
        this.lines.append(this.config['endpoint'] + ' <- ' + record.message)

Log.extend('paper', lambda config: PaperChannel(config))

def go(request):
    Log.info('shipped')
    Log.channel('custom').warning('loud')
    lines = list(Log.channel().getLogger().lines)
    fake = Log.fake()
    Log.info('hidden from papertrail', {'user': 1})
    Log.channel('custom').error('also recorded')
    fake.assertLogged('info', 'hidden')
    fake.assertLogged('error', lambda record: record.message == 'also recorded')
    fake.assertNotLogged('critical')
    failed = None
    try:
        fake.assertNothingLogged()
    except AssertionError as error:
        failed = str(error)
    Log.restore()
    Log.info('back')
    return {'lines': lines, 'after': Log.channel().getLogger().lines[-1], 'shouted': SHOUTED, 'failed': failed}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert data["lines"] == ["logs.example.test <- shipped"]
    assert data["after"] == "logs.example.test <- back"
    assert data["shouted"] == ["LOUD"]
    assert "2 record(s)" in data["failed"]

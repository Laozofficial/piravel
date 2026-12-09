"""Queues: sync and database connections, the worker, retries and failed jobs, chains, unique jobs,
queued listeners and mailables, Queue.fake and Bus.fake, the Redis connection, commands."""

import json
import socketserver
import threading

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


def client(project, **options):
    options.setdefault("raise_server_exceptions", True)
    return TestClient(Application(project).asgi(), **options)


def seen(project):
    path = project / "storage" / "seen.log"
    return path.read_text(encoding="utf-8").split() if path.exists() else []


JOBS = """
from pathlib import Path
from piravel import Job
from piravel.contracts import ShouldBeUnique

def note(text):
    path = Path(__file__).resolve().parents[2] / 'storage' / 'seen.log'
    path.parent.mkdir(exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(text + '\\n')

class Ping(Job):
    def __init__(this, name):
        this.name = name

    def handle(this):
        note(f'ping:{this.name}:{this.attempts()}')

class Flaky(Job):
    tries = 3
    backoff = 0

    def __init__(this, failUntil):
        this.failUntil = failUntil

    def handle(this):
        note(f'flaky:{this.attempts()}')
        if this.attempts() < this.failUntil:
            raise RuntimeError('not yet')

    def failed(this, exception):
        note(f'flaky-failed:{exception}')

class Doomed(Job):
    tries = 2

    def handle(this):
        raise ValueError('always broken')

    def failed(this, exception):
        note(f'doomed-failed:{type(exception).__name__}')

class Releaser(Job):
    def handle(this):
        note(f'releaser:{this.attempts()}')
        if this.attempts() == 1:
            this.release(0)

class Once(Job, ShouldBeUnique):
    uniqueFor = 60

    def __init__(this, key):
        this.key = key

    def uniqueId(this):
        return this.key

    def handle(this):
        note(f'once:{this.key}')
"""


def useSqlite(project):
    write(project, "config/database.py", """
config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}
""")
    write(project, "database/__init__.py", "")
    write(project, "database/migrations/__init__.py", "")
    write(project, "app/__init__.py", "")
    write(project, "app/Jobs/__init__.py", "")
    write(project, "app/Jobs/Work.py", JOBS)
    write(project, "config/cache.py", "config = {'default': 'array', 'stores': {'array': {'driver': 'array'}}}\n")


def test_sync_connection_runs_jobs_now_and_bus_fake_records_them(project):
    useSqlite(project)
    write(project, "config/queue.py", "config = {'default': 'sync', 'connections': {'sync': {'driver': 'sync'}}, 'failed': {'driver': 'array'}}\n")
    write(project, "routes/web.py", """
from piravel import Bus, Route, dispatch
from app.Jobs.Work import Doomed, Ping, Flaky

def go(request):
    Ping.dispatch('a')
    dispatch(Ping('b')).onQueue('other')
    Ping.dispatchSync('c')
    Ping.dispatchIf(False, 'never')
    Bus.chain([Ping('chain1'), Ping('chain2')]).dispatch()
    try:
        Doomed.dispatchSync()
        raised = None
    except ValueError as error:
        raised = str(error)
    return {'raised': raised}

def faked(request):
    Bus.fake()
    Ping.dispatch('x')
    Ping.dispatch('y').onQueue('fast')
    Bus.chain([Ping('first'), Ping('second')]).dispatch()
    Ping.dispatchSync('sync')
    Bus.assertDispatched(Ping)
    Bus.assertDispatched(Ping, lambda job: job.name == 'y' and job.queue == 'fast')
    Bus.assertDispatchedTimes(Ping, 3)
    Bus.assertDispatchedSync(Ping, lambda job: job.name == 'sync')
    Bus.assertNotDispatched(Doomed)
    Bus.assertChained([Ping, Ping])
    Bus.assertDispatchedWithoutChain(Ping, lambda job: job.name == 'x')
    try:
        Bus.assertNothingDispatched()
        wrong = False
    except AssertionError:
        wrong = True
    Bus.restore()
    return {'wrong': wrong, 'count': len(Bus.fake().dispatchedJobs)}

Route.get('/go', go)
Route.get('/faked', faked)
""")
    http = client(project)
    assert http.get("/go").json() == {"raised": "always broken"}
    assert seen(project) == ["ping:a:1", "ping:b:1", "ping:c:1", "ping:chain1:1", "ping:chain2:1", "doomed-failed:ValueError"]
    assert http.get("/faked").json() == {"wrong": True, "count": 0}
    assert seen(project)[-1] == "doomed-failed:ValueError"


def test_database_queue_worker_retries_failed_jobs_and_commands(project, console):
    useSqlite(project)
    write(project, "config/queue.py", """
config = {'default': 'database', 'connections': {'database': {'driver': 'database', 'table': 'jobs', 'queue': 'default', 'retry_after': 90}},
          'failed': {'driver': 'database', 'table': 'failed_jobs'}}
""")
    for command in ("queue:table", "queue:failed-table"):
        code, out, err = run(console, command)
        assert code == 0 and "Created database/migrations/" in out, err
    code, out, err = run(console, "migrate")
    assert code == 0, err
    write(project, "routes/web.py", """
from piravel import Queue, Route, dispatch
from snakeorm import DB
from app.Jobs.Work import Doomed, Flaky, Once, Ping, Releaser

def push(request):
    Ping.dispatch('first')
    Ping.dispatch('later').delay(3600)
    Flaky.dispatch(2)
    Doomed.dispatch()
    Releaser.dispatch()
    Once.dispatch('k1')
    Once.dispatch('k1')
    Once.dispatch('k2')
    return {'size': Queue.size(), 'rows': DB.table('jobs').count()}

def state(request):
    return {'jobs': [[row['queue'], row['attempts'], row['available_at'] > row['created_at']] for row in DB.table('jobs').orderBy('id').get()],
            'failed': [[row['queue'], row['exception'].splitlines()[-1]] for row in DB.table('failed_jobs').get()]}

Route.get('/push', push)
Route.get('/state', state)
""")
    http = client(project)
    pushed = http.get("/push").json()
    assert pushed == {"size": 7, "rows": 7}
    code, out, err = run(console, "queue:work", "--once")
    assert code == 0 and "RUNNING" in out and "DONE" in out, err
    assert seen(project) == ["ping:first:1"]
    code, out, err = run(console, "queue:work", "--stop-when-empty", "--tries=3")
    assert code == 0, err
    log = seen(project)
    assert "flaky:1" in log and "flaky:2" in log and "flaky-failed" not in "".join(log)
    assert "doomed-failed:ValueError" in log
    assert log.count("releaser:1") == 1 and log.count("releaser:2") == 1
    assert log.count("once:k1") == 1 and log.count("once:k2") == 1
    state = http.get("/state").json()
    assert state["jobs"] == [["default", 0, True]]
    assert len(state["failed"]) == 1 and "always broken" in state["failed"][0][1]
    code, out, err = run(console, "queue:failed")
    assert code == 0 and "Doomed" in out
    failedId = [line for line in out.splitlines() if "Doomed" in line and line.startswith("|")][0].split("|")[1].strip()
    code, out, err = run(console, "queue:retry", failedId)
    assert code == 0 and "pushed back" in out
    assert http.get("/state").json()["failed"] == []
    code, out, err = run(console, "queue:work", "--stop-when-empty")
    assert seen(project).count("doomed-failed:ValueError") == 2
    code, out, err = run(console, "queue:forget", "999")
    assert code == 1
    code, out, err = run(console, "queue:flush")
    assert code == 0 and http.get("/state").json()["failed"] == []
    code, out, err = run(console, "queue:clear")
    assert code == 0 and "Cleared 1 jobs" in out
    assert http.get("/state").json()["jobs"] == []
    code, out, err = run(console, "queue:restart")
    assert code == 0 and "restart" in out.lower()
    code, out, err = run(console, "make:job", "ProcessPodcast")
    assert code == 0 and (project / "app/Jobs/ProcessPodcast.py").read_text(encoding="utf-8").startswith("from piravel import Job")


def test_queued_listeners_and_mailables_go_through_the_queue(project, console):
    useSqlite(project)
    write(project, "config/queue.py", """
config = {'default': 'database', 'connections': {'database': {'driver': 'database', 'table': 'jobs'}}, 'failed': {'driver': 'array'}}
""")
    write(project, "config/mail.py", "config = {'default': 'array', 'mailers': {'array': {'transport': 'array'}}, 'from': {'address': 'hello@example.com', 'name': 'Piravel'}}\n")
    run(console, "queue:table")
    assert run(console, "migrate")[0] == 0
    write(project, "app/Events/__init__.py", "")
    write(project, "app/Events/OrderShipped.py", """
from piravel import Dispatchable

class OrderShipped(Dispatchable):
    def __init__(this, orderId):
        this.orderId = orderId
""")
    write(project, "app/Listeners/__init__.py", "")
    write(project, "app/Listeners/SendShipmentNotification.py", """
from piravel import ShouldQueue
from app.Events.OrderShipped import OrderShipped
from app.Jobs.Work import note

class SendShipmentNotification(ShouldQueue):
    queue = 'listeners'

    def handle(this, event: OrderShipped):
        note(f'listener:{event.orderId}')
""")
    write(project, "app/Mail/__init__.py", "")
    write(project, "app/Mail/Welcome.py", """
from piravel import Content, Envelope, Mailable, ShouldQueue

class Welcome(Mailable, ShouldQueue):
    def __init__(this, name):
        this.name = name

    def envelope(this):
        return Envelope(subject=f'Welcome {this.name}', to=['ada@example.com'])

    def content(this):
        return Content(htmlString='<p>Hello {{ $name }}</p>')
""")
    write(project, "routes/web.py", """
from piravel import Mail, Queue, Route
from snakeorm import DB
from app.Events.OrderShipped import OrderShipped
from app.Mail.Welcome import Welcome

def go(request):
    OrderShipped.dispatch(7)
    Mail.to('ada@example.com').send(Welcome('Ada'))
    Welcome('Grace').later(60)
    rows = [[row['queue'], __import__('json').loads(row['payload'])['displayName'], row['available_at'] > row['created_at']] for row in DB.table('jobs').orderBy('id').get()]
    return {'rows': rows, 'sent': len(Mail.mailer('array').transport().messages())}

def faked(request):
    Queue.fake()
    OrderShipped.dispatch(8)
    Queue.assertPushedOn('listeners', 'CallQueuedListener')
    Queue.assertPushed('CallQueuedListener', lambda job, queue: job.event.orderId == 8 and queue == 'listeners')
    Queue.assertCount(1)
    Queue.assertNotPushed('SendQueuedMailable')
    Queue.restore()
    return {'ok': True}

Route.get('/go', go)
Route.get('/faked', faked)
""")
    http = client(project)
    data = http.get("/go").json()
    assert data["sent"] == 0
    assert data["rows"] == [["listeners", "app.Listeners.SendShipmentNotification.SendShipmentNotification", False],
                            ["default", "app.Mail.Welcome.Welcome", False],
                            ["default", "app.Mail.Welcome.Welcome", True]]
    assert http.get("/faked").json() == {"ok": True}
    code, out, err = run(console, "queue:work", "--queue=listeners,default", "--stop-when-empty")
    assert code == 0, err
    assert seen(project) == ["listener:7"]
    # The worker ran in this process, so the array mailer it used is the one we can read
    from piravel.mail import Mail

    assert [[message.getSubject(), [address.email for address in message.getTo()]] for message in Mail.mailer("array").transport().messages()] == [["Welcome Ada", ["ada@example.com"]]]


class _FakeRedisHandler(socketserver.StreamRequestHandler):
    def _readCommand(this):
        header = this.rfile.readline()
        if not header:
            return None
        parts = []
        for _ in range(int(header[1:])):
            length = int(this.rfile.readline()[1:])
            parts.append(this.rfile.read(length))
            this.rfile.readline()
        return parts

    def _reply(this, value):
        if value is None:
            this.wfile.write(b"$-1\r\n")
        elif isinstance(value, int):
            this.wfile.write(f":{value}\r\n".encode())
        elif isinstance(value, bytes):
            this.wfile.write(f"${len(value)}\r\n".encode() + value + b"\r\n")
        elif isinstance(value, list):
            this.wfile.write(f"*{len(value)}\r\n".encode())
            for item in value:
                this._reply(item)
        else:
            this.wfile.write(f"+{value}\r\n".encode())

    def handle(this):
        lists, zsets = this.server.lists, this.server.zsets
        while True:
            parts = this._readCommand()
            if parts is None:
                return
            command = parts[0].upper()
            if command == b"RPUSH":
                lists.setdefault(parts[1], []).append(parts[2])
                this._reply(len(lists[parts[1]]))
            elif command == b"LPOP":
                items = lists.get(parts[1]) or []
                this._reply(items.pop(0) if items else None)
            elif command == b"LLEN":
                this._reply(len(lists.get(parts[1]) or []))
            elif command == b"ZADD":
                zsets.setdefault(parts[1], {})[parts[3]] = float(parts[2])
                this._reply(1)
            elif command == b"ZCARD":
                this._reply(len(zsets.get(parts[1]) or {}))
            elif command == b"ZREM":
                this._reply(1 if (zsets.get(parts[1]) or {}).pop(parts[2], None) is not None else 0)
            elif command == b"ZRANGEBYSCORE":
                high = float("inf") if parts[3] == b"+inf" else float(parts[3])
                this._reply([member for member, score in (zsets.get(parts[1]) or {}).items() if score <= high])
            elif command == b"DEL":
                removed = sum(1 for key in parts[1:] if lists.pop(key, None) is not None or zsets.pop(key, None) is not None)
                this._reply(removed)
            else:
                this._reply("OK")


def test_redis_queue_pushes_pops_delays_and_releases(project):
    useSqlite(project)
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _FakeRedisHandler)
    server.daemon_threads, server.block_on_close = True, False
    server.lists, server.zsets = {}, {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        write(project, "config/database.py", f"""
config = {{'default': 'sqlite', 'connections': {{'sqlite': {{'driver': 'sqlite', 'database': ':memory:'}}}},
          'redis': {{'default': {{'host': '127.0.0.1', 'port': {port}}}}}}}
""")
        write(project, "config/queue.py", """
config = {'default': 'redis', 'connections': {'redis': {'driver': 'redis', 'connection': 'default', 'queue': 'default', 'retry_after': 90}}, 'failed': {'driver': 'array'}}
""")
        write(project, "routes/web.py", """
from piravel import Queue, Route
from piravel.queue import WorkerOptions
from app.Jobs.Work import Ping, Releaser

def go(request):
    Ping.dispatch('r1')
    Ping.dispatch('delayed').delay(3600)
    Releaser.dispatch()
    size = Queue.size()
    worker = Queue.manager.worker()
    ran = 0
    while worker.runNextJob(None, None, WorkerOptions(maxTries=3)):
        ran += 1
    return {'size': size, 'ran': ran, 'left': Queue.size()}

Route.get('/go', go)
""")
        data = client(project).get("/go").json()
    finally:
        server.shutdown()
        server.server_close()
    # The releaser went back onto the delayed set with no delay, so the next pop ran it again
    assert data == {"size": 3, "ran": 3, "left": 1}
    assert seen(project) == ["ping:r1:1", "releaser:1", "releaser:2"]
    delayed = server.zsets.get(b"queues:default:delayed") or {}
    assert len(delayed) == 1 and server.lists.get(b"queues:default") == [] and not server.zsets.get(b"queues:default:reserved")
    assert [json.loads(member)["displayName"].rsplit(".", 1)[-1] for member in delayed] == ["Ping"]

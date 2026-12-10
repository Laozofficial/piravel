"""Built-in job middleware (WithoutOverlapping, RateLimited, ThrottlesExceptions, Skip), the worker's
timeout, maxExceptions and failOnTimeout, ShouldBeEncrypted, maintenance mode, the SQS driver and
queue:monitor / queue:prune-failed."""

import io
import json

import pytest
from venom_console import Application as ConsoleApplication
from venom_console.output import Output


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def seen(project):
    path = project / "storage" / "seen.log"
    return path.read_text(encoding="utf-8").split() if path.exists() else []


JOBS = """
import time
from pathlib import Path
from venom import Job
from venom.contracts import ShouldBeEncrypted
from venom.queue.middleware import RateLimited, Skip, ThrottlesExceptions, WithoutOverlapping

def note(text):
    path = Path(__file__).resolve().parents[2] / 'storage' / 'seen.log'
    path.parent.mkdir(exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(text + '\\n')

class Guarded(Job):
    def __init__(this, key):
        this.key = key

    def middleware(this):
        return [WithoutOverlapping(this.key).releaseAfter(30).expireAfter(60)]

    def handle(this):
        note(f'guarded:{this.key}')

class Limited(Job):
    def __init__(this, key):
        this.key = key

    def middleware(this):
        return [RateLimited('imports')]

    def handle(this):
        note(f'limited:{this.key}')

class Flaky(Job):
    def middleware(this):
        return [ThrottlesExceptions(2, 60)]

    def handle(this):
        note('flaky')
        raise RuntimeError('service down')

class Skipped(Job):
    def __init__(this, skip):
        this.skip = skip

    def middleware(this):
        return [Skip.when(this.skip)]

    def handle(this):
        note(f'skipped-ran:{this.skip}')

class Slow(Job):
    timeout = 1
    failOnTimeout = True

    def handle(this):
        for _ in range(100):
            time.sleep(0.05)
        note('slow-finished')

class Grumpy(Job):
    tries = 10
    maxExceptions = 2

    def handle(this):
        note(f'grumpy:{this.attempts()}')
        raise ValueError('nope')

class Secret(Job, ShouldBeEncrypted):
    def __init__(this, token):
        this.token = token

    def handle(this):
        note(f'secret:{this.token}')
"""

MEMORY_QUEUE = """
from venom.queue import QueueConnection, QueuedJob

STORE = {'jobs': []}

class MemoryQueue(QueueConnection):
    def pushRaw(this, payload, queue, options=None):
        STORE['jobs'].append((queue, payload, 0))
        return len(STORE['jobs'])

    def laterRaw(this, delaySeconds, payload, queue, options=None):
        return this.pushRaw(payload, queue, options)

    def pop(this, queue=None):
        name = this.queueName(queue)
        for index, (jobQueue, payload, attempts) in enumerate(STORE['jobs']):
            if jobQueue == name:
                del STORE['jobs'][index]
                return QueuedJob(this, name, payload, index, attempts + 1)
        return None

    def size(this, queue=None):
        return len([entry for entry in STORE['jobs'] if entry[0] == this.queueName(queue)])

    def clear(this, queue=None):
        count = this.size(queue)
        STORE['jobs'] = [entry for entry in STORE['jobs'] if entry[0] != this.queueName(queue)]
        return count

    def deleteReserved(this, queue, job):
        pass

    def release(this, queue, job, delaySeconds):
        STORE['jobs'].append((queue, job.getRawBody(), job.attempts()))
"""


def setUp(project):
    write(project, "app/Jobs/__init__.py", "")
    write(project, "app/Jobs/Guarded.py", JOBS)
    write(project, "app/MemoryQueue.py", MEMORY_QUEUE)
    write(project, "config/cache.py", "config = {'default': 'array', 'stores': {'array': {'driver': 'array'}}}\n")
    write(project, "config/queue.py", """
config = {'default': 'sync', 'connections': {'sync': {'driver': 'sync'}, 'memory': {'driver': 'memory', 'queue': 'default'}},
          'failed': {'driver': 'array'}}
""")
    write(project, "bootstrap/providers.py", "dontDiscover = ['*']\nproviders = ['app.Providers.QueueProvider']\n")
    write(project, "app/Providers/QueueProvider.py", """
from venom import Queue, ServiceProvider
from app.MemoryQueue import MemoryQueue

class QueueProvider(ServiceProvider):
    def register(this):
        Queue.extend('memory', lambda config, name: MemoryQueue(config, name))
""")
    from venom.support.project import bootApplication

    return bootApplication()


def test_overlap_rate_limit_throttle_and_skip_middleware(project):
    setUp(project)
    from app.Jobs.Guarded import Flaky, Guarded, Limited, Skipped
    from venom import Cache, Limit, RateLimiter

    lock = Cache.lock("laravel-queue-overlap:app.Jobs.Guarded.Guarded:a", 60)
    assert lock.get()
    Guarded.dispatch("a")
    lock.release()
    Guarded.dispatch("a")
    assert seen(project) == ["guarded:a"]

    RateLimiter.for_("imports", lambda job: Limit.perMinute(1).by(job.key))
    Limited.dispatch("x")
    Limited.dispatch("x")
    Limited.dispatch("y")
    assert seen(project)[1:] == ["limited:x", "limited:y"]

    for _ in range(4):
        Flaky.dispatch()
    assert seen(project).count("flaky") == 2

    Skipped.dispatch(True)
    Skipped.dispatch(False)
    assert seen(project)[-1] == "skipped-ran:False" and "skipped-ran:True" not in seen(project)


def test_worker_enforces_timeout_max_exceptions_encryption_and_maintenance(project):
    application = setUp(project)
    from app.Jobs.Guarded import Grumpy, Secret, Slow
    from app.MemoryQueue import STORE
    from venom.queue import Queue, TimeoutExceededException, WorkerOptions

    STORE["jobs"] = []
    worker = Queue.manager.worker()
    options = WorkerOptions(maxTries=1, timeout=60)

    Slow.dispatch().onConnection("memory")
    assert worker.runNextJob("memory", None, options)
    failed = Queue.manager.failedProvider().all()
    assert len(failed) == 1 and "TimeoutExceededException" in failed[0]["exception"]
    assert "slow-finished" not in seen(project)
    assert TimeoutExceededException.__name__ == "TimeoutExceededException"

    Grumpy.dispatch().onConnection("memory")
    while worker.runNextJob("memory", None, WorkerOptions(maxTries=10)):
        pass
    assert seen(project) == ["grumpy:1", "grumpy:2"]
    assert len(Queue.manager.failedProvider().all()) == 2

    Secret.dispatch("s3cr3t").onConnection("memory")
    payload = json.loads(STORE["jobs"][0][1])
    assert payload["encrypted"] is True and "s3cr3t" not in payload["data"]["command"]

    down = application.storagePath("framework", "down")
    down.parent.mkdir(parents=True, exist_ok=True)
    down.write_text("{}", encoding="utf-8")
    assert worker.runNextJob("memory", None, WorkerOptions()) is False
    assert worker.daemon("memory", None, WorkerOptions(stopWhenEmpty=True)) == 0
    assert len(STORE["jobs"]) == 1
    assert worker.runNextJob("memory", None, WorkerOptions(force=True))
    assert seen(project)[-1] == "secret:s3cr3t"
    down.unlink()


def test_queue_monitor_fires_queue_busy_and_prune_failed(project):
    setUp(project)
    from app.Jobs.Guarded import Secret
    from app.MemoryQueue import STORE
    from venom import Event
    from venom.console.artisan import Artisan
    from venom.console.commands.queue import QueueMonitorCommand, QueuePruneFailedCommand
    from venom.queue import Queue, QueueBusy

    STORE["jobs"] = []
    for index in range(3):
        Secret.dispatch(str(index)).onConnection("memory")
    busy = []
    Event.listen(QueueBusy, lambda event: busy.append((event.connection, event.queue, event.size)))
    stream = io.StringIO()
    console = ConsoleApplication("Test", "0", Output(stream, stream, color=False))
    console._discovered = True
    console.add(QueueMonitorCommand, QueuePruneFailedCommand)
    Artisan.useApplication(console)
    try:
        assert Artisan.call("queue:monitor", {"queues": "memory:default,sync:default", "--max": 2}) == 0
        assert "ALERT" in Artisan.output() and "[memory] default" in Artisan.output()
        assert busy == [("memory", "default", 3)]
        Queue.manager.failedProvider().log("memory", "default", json.dumps({"uuid": "u1"}), RuntimeError("old"))
        Queue.manager.failedProvider().rows[0]["failed_at"] = "2000-01-01 00:00:00"
        assert Artisan.call("queue:prune-failed --hours=48") == 0
        assert Queue.manager.failedProvider().all() == []
    finally:
        Artisan.useApplication(None)


class FakeSqs:
    def __init__(this):
        this.messages = []
        this.calls = []

    def send_message(this, **options):
        this.calls.append(("send", options))
        this.messages.append({"MessageId": str(len(this.messages) + 1), "ReceiptHandle": f"r{len(this.messages) + 1}",
                              "Body": options["MessageBody"], "Attributes": {"ApproximateReceiveCount": "1"}})
        return {"MessageId": this.messages[-1]["MessageId"]}

    def receive_message(this, **options):
        this.calls.append(("receive", options))
        return {"Messages": [this.messages.pop(0)]} if this.messages else {}

    def delete_message(this, **options):
        this.calls.append(("delete", options))

    def change_message_visibility(this, **options):
        this.calls.append(("visibility", options))

    def get_queue_attributes(this, **options):
        return {"Attributes": {"ApproximateNumberOfMessages": str(len(this.messages))}}

    def purge_queue(this, **options):
        this.messages = []


def test_sqs_driver_talks_to_the_client_and_hints_at_boto3(project):
    setUp(project)
    from app.Jobs.Guarded import Secret
    from venom.queue import WorkerOptions, Queue
    from venom.queue.sqs import SqsQueue

    client = FakeSqs()
    sqs = SqsQueue({"driver": "sqs", "prefix": "https://sqs.test/123/", "queue": "default", "suffix": "-prod"}, "sqs", client)
    assert sqs.getQueueUrl(None) == "https://sqs.test/123/default-prod"
    sqs.push(Secret("q1"))
    sqs.later(5000, Secret("q2"))
    assert client.calls[1][1]["DelaySeconds"] == 900 and sqs.size() == 2
    Queue.manager.connections["sqs"] = sqs
    Queue.manager.config["connections"]["sqs"] = {"driver": "sqs"}
    worker = Queue.manager.worker()
    assert worker.runNextJob("sqs", None, WorkerOptions())
    assert seen(project) == ["secret:q1"]
    assert ("delete", {"QueueUrl": "https://sqs.test/123/default-prod", "ReceiptHandle": "r1"}) in client.calls
    assert sqs.clear() == 1 and sqs.size() == 0

    try:
        import boto3  # noqa: F401
    except ImportError:
        with pytest.raises(ImportError, match=r"venom-framework\[sqs\]"):
            SqsQueue({"driver": "sqs"}, "sqs").size()

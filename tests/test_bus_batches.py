"""Job batches: Bus.batch with then/catch/finally/progress, Batchable, the job_batches table, Bus.findBatch,
queue:batches-table and queue:prune-batches, and Bus.fake().assertBatched."""

import io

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
from pathlib import Path
from venom import Job
from venom.queue.batching import Batchable

def note(text):
    path = Path(__file__).resolve().parents[2] / 'storage' / 'seen.log'
    path.parent.mkdir(exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(text + '\\n')

def whenCaught(batch, error):
    note(f'catch:{type(error).__name__}:{batch.failedJobs}')

def whenFinished(batch):
    note(f'finally:{batch.pendingJobs}:{batch.failedJobs}')

def whenDone(batch):
    note('then')

class Import(Job, Batchable):
    def __init__(this, row):
        this.row = row

    def handle(this):
        if this.batch() is not None and this.batch().cancelled():
            note(f'skipped:{this.row}')
            return
        note(f'import:{this.row}')

class Broken(Job, Batchable):
    def handle(this):
        raise ValueError('bad row')
"""


def setUp(project, queue):
    write(project, "config/database.py", """
config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}
""")
    write(project, "database/__init__.py", "")
    write(project, "database/migrations/__init__.py", "")
    write(project, "app/Jobs/__init__.py", "")
    write(project, "app/Jobs/Rows.py", JOBS)
    write(project, "config/cache.py", "config = {'default': 'array', 'stores': {'array': {'driver': 'array'}}}\n")
    write(project, "config/queue.py", queue)


def console(*commands):
    stream = io.StringIO()
    app = ConsoleApplication("Test", "0", Output(stream, stream, color=False))
    app._discovered = True
    app.add(*commands)
    return app, stream


def test_a_batch_on_the_sync_queue_runs_its_callbacks_and_reports_progress(project):
    setUp(project, "config = {'default': 'sync', 'connections': {'sync': {'driver': 'sync'}}, 'failed': {'driver': 'array'}, "
                   "'batching': {'driver': 'array'}}\n")
    from venom import Bus
    from venom.support.project import bootApplication

    bootApplication()
    from app.Jobs.Rows import Import

    events = []
    batch = (Bus.batch([Import(1), Import(2)])
             .then(lambda batch: events.append(("then", batch.progress())))
             .progress(lambda batch: events.append(("progress", batch.processedJobs())))
             .finally_(lambda batch: events.append(("finally", batch.finished())))
             .name("Import rows").dispatch())
    assert seen(project) == ["import:1", "import:2"]
    assert events == [("progress", 1), ("progress", 2), ("then", 100), ("finally", True)]
    assert batch.name == "Import rows" and batch.totalJobs == 2 and batch.pendingJobs == 0
    assert batch.progress() == 100 and batch.finished() and not batch.hasFailures()
    assert Bus.findBatch(batch.id).toArray()["processedJobs"] == 2

    empty = []
    Bus.batch([]).then(lambda batch: empty.append("then")).dispatch()
    assert empty == ["then"]

    fake = Bus.fake()
    Bus.batch([Import(3)]).name("faked").onQueue("imports").dispatch()
    fake.assertBatched(lambda pending: pending.batchName == "faked" and pending.options["queue"] == "imports"
                       and len(pending.jobs) == 1)
    fake.assertBatchCount(1)
    Bus.assertBatched(lambda pending: pending.batchName == "faked")   # on the facade, as in Laravel
    Bus.assertBatchCount(1)
    Bus.restore()
    assert "import:3" not in seen(project)


def test_a_database_batch_records_failures_cancels_and_prunes(project):
    setUp(project, """
config = {'default': 'database', 'connections': {'database': {'driver': 'database', 'table': 'jobs'}},
          'failed': {'driver': 'array'}}
""")
    from venom.console.commands.queue import QueueBatchesTableCommand, QueuePruneBatchesCommand, QueueTableCommand
    from venomorm.venom.commands import MigrateCommand

    app, stream = console(QueueTableCommand, QueueBatchesTableCommand, QueuePruneBatchesCommand, MigrateCommand)
    for name in ("queue:table", "queue:batches-table", "migrate"):
        assert app.run([name]) == 0, stream.getvalue()
    assert "create_job_batches_table" in stream.getvalue()

    from venom import Bus
    from venom.console.artisan import Artisan
    from venom.queue import Queue, WorkerOptions
    from venom.support.project import bootApplication
    from venomorm import DB

    bootApplication()
    from app.Jobs.Rows import Broken, Import, whenCaught, whenDone, whenFinished

    batch = Bus.batch([Import(1), Broken(), Import(2)]).then(whenDone).catch(whenCaught).finally_(whenFinished).dispatch()
    assert DB.table("job_batches").count() == 1 and Queue.size() == 3
    worker = Queue.manager.worker()
    while worker.runNextJob(None, None, WorkerOptions(maxTries=1)):
        pass
    assert seen(project) == ["import:1", "catch:ValueError:1", "skipped:2", "finally:1:1"]
    stored = Bus.findBatch(batch.id)
    assert stored.cancelled() and stored.hasFailures() and len(stored.failedJobIds) == 1
    assert stored.processedJobs() == 2 and stored.progress() == 67

    DB.table("job_batches").where("id", batch.id).update({"created_at": 1000})
    Artisan.useApplication(app)
    try:
        assert Artisan.call("queue:prune-batches", {"--hours": 1}) == 0
        assert "1 entries deleted." in Artisan.output()
    finally:
        Artisan.useApplication(None)
    assert Bus.findBatch(batch.id) is None

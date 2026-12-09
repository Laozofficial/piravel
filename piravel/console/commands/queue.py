"""Queue console commands: make:job, queue:work, queue:listen, queue:table, queue:failed-table,
queue:failed, queue:retry, queue:forget, queue:flush, queue:clear, queue:restart."""

from __future__ import annotations

import json
import time

from piravel.console import Command
from piravel.console.commands.auth import ProjectCommand
from piravel.console.commands.make.generator import GeneratorCommand
from piravel.console.commands.orm import RequiresSnakeorm
from piravel.support.project import bootApplication


class MakeJobCommand(GeneratorCommand):
    signature = "make:job {name : The name of the job} {--sync : Run in the same process, never on the queue} {--force : Overwrite if it exists}"
    description = "Create a new job class"
    type = "Job"
    folder = ("app", "Jobs")

    def handle(this) -> int:
        stub = "job.sync.stub" if this.option("sync") else "job.stub"
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), stub, {}) else 1


class QueueWorkCommand(Command):
    signature = (
        "queue:work {connection? : The queue connection to work}"
        " {--queue= : The queue names to work, comma separated, in priority order}"
        " {--once : Process one job and stop}"
        " {--stop-when-empty : Stop when the queue is empty}"
        " {--tries=1 : How many times to attempt a job before logging it as failed}"
        " {--backoff=0 : Seconds to wait before retrying a job that raised, or a comma separated list per attempt}"
        " {--timeout=60 : Seconds a job may run}"
        " {--sleep=3 : Seconds to sleep when no job is available}"
        " {--max-jobs=0 : Stop after this many jobs}"
        " {--max-time=0 : Stop after this many seconds}"
        " {--rest=0 : Seconds to rest between jobs}"
        " {--force : Run even in maintenance mode}"
    )
    description = "Start processing jobs on the queue as a daemon"

    def handle(this) -> int:
        from piravel.queue import Queue, WorkerOptions

        bootApplication()
        connectionName = this.argument("connection") or None
        queues = this.option("queue") or None
        options = WorkerOptions(
            maxTries=int(this.option("tries") or 1),
            backoff=this.option("backoff") or 0,
            timeout=int(this.option("timeout") or 60),
            sleep=float(this.option("sleep") or 3),
            maxJobs=int(this.option("max-jobs") or 0),
            maxTime=int(this.option("max-time") or 0),
            stopWhenEmpty=this.hasOption("stop-when-empty"),
            force=this.hasOption("force"),
            rest=float(this.option("rest") or 0),
        )
        worker = Queue.manager.worker()
        label = connectionName or Queue.getDefaultDriver()
        this.info(f"Processing jobs from the [{queues or Queue.connection(connectionName).defaultQueue}] queue on [{label}].")
        if this.hasOption("once"):
            worker.runNextJob(connectionName, queues, options, output=this.line)
            return 0
        try:
            return worker.daemon(connectionName, queues, options, output=this.line)
        except KeyboardInterrupt:
            this.newLine()
            this.comment("Worker stopped.")
            return 0


class QueueListenCommand(QueueWorkCommand):
    signature = QueueWorkCommand.signature.replace("queue:work", "queue:listen", 1)
    description = "Listen to a given queue (the same as queue:work here)"


class QueueTableCommand(RequiresSnakeorm, ProjectCommand):
    signature = "queue:table"
    description = "Create a migration for the queue jobs database table"

    def handle(this) -> int:
        this.writeMigration("create_jobs_table", "create_jobs_table.stub")
        return 0


class QueueFailedTableCommand(RequiresSnakeorm, ProjectCommand):
    signature = "queue:failed-table"
    description = "Create a migration for the failed queue jobs database table"

    def handle(this) -> int:
        this.writeMigration("create_failed_jobs_table", "create_failed_jobs_table.stub")
        return 0


class QueueFailedCommand(Command):
    signature = "queue:failed"
    description = "List all of the failed queue jobs"

    def handle(this) -> int:
        from piravel.queue import Queue

        bootApplication()
        rows = Queue.manager.failedProvider().all()
        if not rows:
            this.info("No failed jobs found.")
            return 0
        this.table(["ID", "Connection", "Queue", "Class", "Failed At"],
                   [[str(row["id"]), row["connection"], row["queue"], json.loads(row["payload"]).get("displayName", ""), str(row["failed_at"])] for row in rows])
        return 0


class QueueRetryCommand(Command):
    signature = "queue:retry {id?* : The ID of the failed job, or 'all'} {--queue= : Retry every failed job of this queue}"
    description = "Retry a failed queue job"

    def handle(this) -> int:
        from piravel.queue import Queue

        bootApplication()
        provider = Queue.manager.failedProvider()
        ids = list(this.argument("id") or [])
        if this.option("queue"):
            ids = provider.ids(this.option("queue"))
        elif ids == ["all"] or not ids:
            ids = provider.ids()
        retried = 0
        for id in ids:
            row = provider.find(id)
            if row is None:
                this.error(f"Unable to find failed job with ID [{id}].")
                continue
            payload = json.loads(row["payload"])
            payload["attempts"] = 0
            Queue.connection(row["connection"]).pushRaw(json.dumps(payload), row["queue"])
            provider.forget(row["id"])
            this.info(f"The failed job [{id}] has been pushed back onto the queue.")
            retried += 1
        if not retried and not ids:
            this.info("No failed jobs to retry.")
        return 0


class QueueForgetCommand(Command):
    signature = "queue:forget {id : The ID of the failed job}"
    description = "Delete a failed queue job"

    def handle(this) -> int:
        from piravel.queue import Queue

        bootApplication()
        if Queue.manager.failedProvider().forget(this.argument("id")):
            this.info("Failed job deleted successfully.")
            return 0
        this.error("No failed job matches the given ID.")
        return 1


class QueueFlushCommand(Command):
    signature = "queue:flush {--hours= : Only flush failed jobs older than this many hours}"
    description = "Flush all of the failed queue jobs"

    def handle(this) -> int:
        from piravel.queue import Queue

        bootApplication()
        hours = int(this.option("hours")) if this.option("hours") else None
        Queue.manager.failedProvider().flush(hours)
        this.info(f"All failed jobs older than {hours} hours deleted successfully." if hours else "All failed jobs deleted successfully.")
        return 0


class QueueClearCommand(Command):
    signature = "queue:clear {connection? : The queue connection to clear} {--queue= : The queue to clear}"
    description = "Delete all of the jobs from the specified queue"

    def handle(this) -> int:
        from piravel.queue import Queue

        bootApplication()
        connection = Queue.connection(this.argument("connection") or None)
        count = connection.clear(this.option("queue") or None)
        this.info(f"Cleared {count} jobs from the [{this.option('queue') or connection.defaultQueue}] queue.")
        return 0


class QueueRestartCommand(Command):
    signature = "queue:restart"
    description = "Restart queue worker daemons after their current job"

    def handle(this) -> int:
        from piravel.cache import Cache

        bootApplication()
        Cache.forever("illuminate:queue:restart", time.time())
        this.info("Broadcasting queue restart signal.")
        return 0

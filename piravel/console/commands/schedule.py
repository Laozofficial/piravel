"""Schedule console commands: schedule:run, schedule:list, schedule:work, schedule:test, schedule:clear-cache."""

from __future__ import annotations

import datetime as dt
import time

from piravel.console import Command
from piravel.support.project import bootApplication


def _stamp() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class ScheduleRunCommand(Command):
    signature = "schedule:run"
    description = "Run the scheduled commands that are due"

    def handle(this) -> int:
        from piravel.console.scheduling import Schedule

        bootApplication()
        now = dt.datetime.now()
        ran = False
        for event in Schedule.events():
            if not event.isDue(now):
                continue
            if event.onOneServerFlag and not event._acquireServerLock(now):
                this.comment(f"Skipping [{event.getSummaryForDisplay()}], it is running on another server.")
                continue
            ran = True
            this.line(f"  {_stamp()} Running [{event.getSummaryForDisplay()}]")
            event.run(this.app)
            state = "DONE" if event.exitCode == 0 else "FAIL"
            runtime = getattr(event, "runtime", 0)
            this.line(f"  {_stamp()} {event.getSummaryForDisplay()} {'.' * max(3, 60 - len(event.getSummaryForDisplay()))} {runtime}ms {state}")
            if event.exception is not None:
                this.error(f"  {type(event.exception).__name__}: {event.exception}")
        Schedule.manager.waitForBackgroundTasks()
        if not ran:
            this.info("No scheduled commands are ready to run.")
        return 0


class ScheduleListCommand(Command):
    signature = "schedule:list {--timezone= : The timezone the next run is shown in}"
    description = "List all scheduled tasks"

    def handle(this) -> int:
        from piravel.console.scheduling import Schedule

        bootApplication()
        events = Schedule.events()
        if not events:
            this.info("No scheduled tasks have been defined.")
            return 0
        rows = []
        for event in events:
            nextRun = event.nextRunDate()
            rows.append([event.getExpression(), event.getSummaryForDisplay(), nextRun.strftime("%Y-%m-%d %H:%M") if nextRun else "never",
                         event.timezoneName or Schedule.manager.timezoneName or "local"])
        this.table(["Expression", "Command", "Next Due", "Timezone"], rows)
        return 0


class ScheduleWorkCommand(Command):
    signature = "schedule:work {--run-output-file= : Append the output of each schedule:run to this file}"
    description = "Start the schedule worker: schedule:run every minute"

    def handle(this) -> int:
        this.info("Running scheduled tasks every minute.")
        lastRun: str | None = None
        try:
            while True:
                minute = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
                if minute != lastRun and dt.datetime.now().second == 0 or lastRun is None:
                    lastRun = minute
                    this.call("schedule:run")
                time.sleep(1)
        except KeyboardInterrupt:
            this.newLine()
            this.comment("Schedule worker stopped.")
            return 0


class ScheduleTestCommand(Command):
    signature = "schedule:test {--name= : The name or command of the scheduled task to run}"
    description = "Run a scheduled command now, due or not"

    def handle(this) -> int:
        from piravel.console.scheduling import Schedule

        bootApplication()
        events = Schedule.events()
        if not events:
            this.info("No scheduled tasks have been defined.")
            return 0
        wanted = this.option("name")
        if wanted:
            matches = [event for event in events if wanted in (event.nameText, event.descriptionText, getattr(event, "command", None))]
            if not matches:
                this.error(f"No scheduled task matches [{wanted}].")
                return 1
            event = matches[0]
        elif len(events) == 1:
            event = events[0]
        else:
            labels = [event.getSummaryForDisplay() for event in events]
            chosen = this.choice("Which command would you like to run?", labels)
            event = events[labels.index(chosen)]
        this.line(f"  Running [{event.getSummaryForDisplay()}]")
        event.run(this.app)
        if event.output:
            this.line(event.output.rstrip())
        this.info(f"  {event.getSummaryForDisplay()} {'DONE' if event.exitCode == 0 else 'FAIL'}")
        return 0 if event.exitCode == 0 else 1


class ScheduleClearCacheCommand(Command):
    signature = "schedule:clear-cache"
    description = "Delete the cached mutex files created by the scheduler"

    def handle(this) -> int:
        from piravel.console.scheduling import Schedule

        bootApplication()
        released = 0
        for event in Schedule.events():
            if event.withoutOverlappingFlag:
                event._releaseMutex()
                released += 1
        this.info(f"{released} mutex(es) cleared." if released else "No mutex files were found.")
        return 0

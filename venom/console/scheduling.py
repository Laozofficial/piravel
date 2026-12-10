"""Task scheduling, Laravel's way, in routes/console.py:

    from venom import Schedule

    Schedule.command('emails:send', ['--force']).daily()
    Schedule.call(lambda: Report.generate()).everyFiveMinutes().withoutOverlapping()
    Schedule.job(Heartbeat()).everyMinute()
    Schedule.exec('node /home/forge/script.js').dailyAt('02:00')

One cron entry drives it all: `* * * * * cd /path && venom schedule:run >> /dev/null 2>&1`,
or `venom schedule:work` while developing. schedule:list shows what is registered and when it
runs next; schedule:test runs one entry by hand.
"""

from __future__ import annotations

import datetime as dt
import io
import subprocess
import threading
import time
import traceback
from typing import Any, Callable, Iterable

DAYS = {"sunday": 0, "monday": 1, "tuesday": 2, "wednesday": 3, "thursday": 4, "friday": 5, "saturday": 6}


class CronExpression:
    """Five fields: minute hour day-of-month month day-of-week. Supports *, n, a-b, a,b, */n, a-b/n and 7 as Sunday."""

    def __init__(this, expression: str) -> None:
        parts = expression.split()
        if len(parts) != 5:
            raise ValueError(f"Cron expression [{expression}] needs five fields.")
        this.expression = expression
        this.fields = [
            this._parse(parts[0], 0, 59),
            this._parse(parts[1], 0, 23),
            this._parse(parts[2], 1, 31),
            this._parse(parts[3], 1, 12),
            {0 if value == 7 else value for value in this._parse(parts[4], 0, 7)},
        ]

    @staticmethod
    def _parse(field: str, low: int, high: int) -> set[int]:
        values: set[int] = set()
        for piece in field.split(","):
            step = 1
            if "/" in piece:
                piece, stepText = piece.split("/", 1)
                step = int(stepText)
            if piece == "*":
                start, end = low, high
            elif "-" in piece:
                startText, endText = piece.split("-", 1)
                start, end = int(startText), int(endText)
            else:
                start = int(piece)
                end = high if step > 1 else start
            values.update(range(start, end + 1, step))
        return values

    def isDue(this, moment: dt.datetime) -> bool:
        minute, hour, day, month, weekday = this.fields
        return (moment.minute in minute and moment.hour in hour and moment.day in day
                and moment.month in month and (moment.isoweekday() % 7) in weekday)

    def nextRunDate(this, after: dt.datetime, limitDays: int = 366 * 5) -> dt.datetime | None:
        """The first minute after `after` the expression matches."""
        minute, hour, day, month, weekday = this.fields
        start = after.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
        current = start.replace(hour=0, minute=0)
        for _ in range(limitDays):
            if current.month in month and current.day in day and (current.isoweekday() % 7) in weekday:
                for candidateHour in sorted(hour):
                    for candidateMinute in sorted(minute):
                        candidate = current.replace(hour=candidateHour, minute=candidateMinute)
                        if candidate >= start:
                            return candidate
            current += dt.timedelta(days=1)
        return None

    def __str__(this) -> str:
        return this.expression


class ScheduledEvent:
    """One scheduled task with Laravel's frequency, filter and hook methods."""

    def __init__(this, schedule: "ScheduleManager", description: str) -> None:
        this.schedule = schedule
        this.expression = "* * * * *"
        this.timezoneName: str | None = None
        this.descriptionText = description
        this.nameText: str | None = None
        this.filters: list[Callable[[], bool]] = []
        this.rejects: list[Callable[[], bool]] = []
        this.environmentsList: list[str] = []
        this.beforeCallbacks: list[Callable] = []
        this.afterCallbacks: list[Callable] = []
        this.successCallbacks: list[Callable] = []
        this.failureCallbacks: list[Callable] = []
        this.withoutOverlappingFlag = False
        this.expiresAfterMinutes = 1440
        this.onOneServerFlag = False
        this.runInBackgroundFlag = False
        this.evenInMaintenance = False
        this.outputPath: str | None = None
        this.outputAppend = False
        this.emailAddresses: list[str] = []
        this.emailOnlyOnFailure = False
        this.output: str = ""
        this.exitCode: int | None = None
        this.exception: BaseException | None = None
        this.mutexNameOverride: str | None = None

    # What runs -------------------------------------------------------------------------------------

    def execute(this, console: Any = None) -> Any:
        raise NotImplementedError

    def run(this, console: Any = None) -> None:
        """Run it now, hooks and mutexes included: what schedule:run does for a due event."""
        if this.withoutOverlappingFlag and not this._acquireMutex():
            return
        try:
            if this.runInBackgroundFlag:
                thread = threading.Thread(target=this._runForeground, args=(console,), daemon=True)
                thread.start()
                this.schedule.backgroundThreads.append(thread)
            else:
                this._runForeground(console)
        finally:
            if this.withoutOverlappingFlag and not this.runInBackgroundFlag:
                this._releaseMutex()

    def _runForeground(this, console: Any) -> None:
        from venom.events import Event

        this.exception = None
        this.output = ""
        for callback in this.beforeCallbacks:
            callback(this)
        started = time.time()
        Event.dispatch("schedule.starting", [this])
        try:
            result = this.execute(console)
            this.exitCode = result if isinstance(result, int) else 0
        except BaseException as error:  # noqa: BLE001
            this.exception = error
            this.exitCode = 1
            this.output += "".join(traceback.format_exception(error))
        this.runtime = round((time.time() - started) * 1000)
        this._deliverOutput()
        for callback in this.afterCallbacks:
            callback(this)
        if this.exitCode == 0:
            for callback in this.successCallbacks:
                callback(this)
            Event.dispatch("schedule.finished", [this, this.runtime])
        else:
            for callback in this.failureCallbacks:
                callback(this)
            Event.dispatch("schedule.failed", [this, this.exception])
        if this.runInBackgroundFlag and this.withoutOverlappingFlag:
            this._releaseMutex()

    def _deliverOutput(this) -> None:
        if this.outputPath:
            from pathlib import Path

            from venom.support.project import basePath

            path = Path(this.outputPath)
            if not path.is_absolute():
                path = basePath() / path
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a" if this.outputAppend else "w", encoding="utf-8") as handle:
                handle.write(this.output)
        if this.emailAddresses and (not this.emailOnlyOnFailure or this.exitCode != 0):
            try:
                from venom.mail import Mail

                Mail.raw(this.output or "(no output)", lambda message: message.to(this.emailAddresses).subject(f"Scheduled task output: {this.getSummaryForDisplay()}"))
            except Exception:  # noqa: BLE001
                pass

    # Due? -------------------------------------------------------------------------------------------

    def isDue(this, now: dt.datetime | None = None) -> bool:
        moment = this._now(now)
        if not CronExpression(this.expression).isDue(moment):
            return False
        return this.filtersPass()

    def filtersPass(this) -> bool:
        if not this.evenInMaintenance and _downForMaintenance():
            return False
        if this.environmentsList:
            from venom.support.config import config

            if str(config("app.env") or "production") not in this.environmentsList:
                return False
        if any(not accept() for accept in this.filters):
            return False
        if any(reject() for reject in this.rejects):
            return False
        return True

    def _now(this, now: dt.datetime | None = None) -> dt.datetime:
        zone = this._zone()
        if now is not None:
            return now.astimezone(zone) if now.tzinfo and zone else now
        return dt.datetime.now(zone) if zone else dt.datetime.now()

    def _zone(this) -> Any:
        name = this.timezoneName or this.schedule.timezoneName
        if not name:
            return None
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)

    def nextRunDate(this, now: dt.datetime | None = None) -> dt.datetime | None:
        return CronExpression(this.expression).nextRunDate(this._now(now))

    def getExpression(this) -> str:
        return this.expression

    def getSummaryForDisplay(this) -> str:
        return this.nameText or this.descriptionText

    def mutexName(this) -> str:
        import hashlib

        return this.mutexNameOverride or ("framework/schedule-" + hashlib.sha1((this.expression + this.descriptionText).encode()).hexdigest())

    def _acquireMutex(this) -> bool:
        from venom.cache import Cache

        return bool(Cache.lock(this.mutexName(), this.expiresAfterMinutes * 60).get())

    def _releaseMutex(this) -> None:
        from venom.cache import Cache

        Cache.lock(this.mutexName(), 1).forceRelease()

    def _acquireServerLock(this, moment: dt.datetime) -> bool:
        from venom.cache import Cache

        key = f"{this.mutexName()}-{moment.strftime('%Y%m%d%H%M')}"
        return bool(Cache.lock(key, 3600).get())

    # The frequency API ----------------------------------------------------------------------------

    def cron(this, expression: str) -> "ScheduledEvent":
        this.expression = expression
        return this

    def spliceIntoPosition(this, position: int, value: Any) -> "ScheduledEvent":
        parts = this.expression.split()
        parts[position - 1] = str(value)
        return this.cron(" ".join(parts))

    def everyMinute(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*")

    def everyTwoMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*/2")

    def everyThreeMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*/3")

    def everyFourMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*/4")

    def everyFiveMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*/5")

    def everyTenMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*/10")

    def everyFifteenMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "*/15")

    def everyThirtyMinutes(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, "0,30")

    def hourly(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, 0)

    def hourlyAt(this, offset: int | Iterable[int]) -> "ScheduledEvent":
        minutes = ",".join(str(value) for value in offset) if not isinstance(offset, int) else str(offset)
        return this.spliceIntoPosition(1, minutes)

    def everyOddHour(this, offset: int = 0) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, offset).spliceIntoPosition(2, "1-23/2")

    def everyTwoHours(this, offset: int = 0) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, offset).spliceIntoPosition(2, "*/2")

    def everyThreeHours(this, offset: int = 0) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, offset).spliceIntoPosition(2, "*/3")

    def everyFourHours(this, offset: int = 0) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, offset).spliceIntoPosition(2, "*/4")

    def everySixHours(this, offset: int = 0) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, offset).spliceIntoPosition(2, "*/6")

    def daily(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, 0).spliceIntoPosition(2, 0)

    def dailyAt(this, timeOfDay: str) -> "ScheduledEvent":
        hour, _colon, minute = timeOfDay.partition(":")
        return this.spliceIntoPosition(2, int(hour)).spliceIntoPosition(1, int(minute or 0))

    def at(this, timeOfDay: str) -> "ScheduledEvent":
        return this.dailyAt(timeOfDay)

    def twiceDaily(this, first: int = 1, second: int = 13) -> "ScheduledEvent":
        return this.twiceDailyAt(first, second, 0)

    def twiceDailyAt(this, first: int = 1, second: int = 13, offset: int = 0) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, offset).spliceIntoPosition(2, f"{first},{second}")

    def weekdays(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(5, "1-5")

    def weekends(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(5, "0,6")

    def days(this, *days: Any) -> "ScheduledEvent":
        flat: list[Any] = []
        for day in days:
            flat.extend(day if isinstance(day, (list, tuple)) else [day])
        numbers = [str(DAYS[str(day).lower()] if isinstance(day, str) and str(day).lower() in DAYS else int(day)) for day in flat]
        return this.spliceIntoPosition(5, ",".join(numbers))

    def sundays(this) -> "ScheduledEvent":
        return this.days(0)

    def mondays(this) -> "ScheduledEvent":
        return this.days(1)

    def tuesdays(this) -> "ScheduledEvent":
        return this.days(2)

    def wednesdays(this) -> "ScheduledEvent":
        return this.days(3)

    def thursdays(this) -> "ScheduledEvent":
        return this.days(4)

    def fridays(this) -> "ScheduledEvent":
        return this.days(5)

    def saturdays(this) -> "ScheduledEvent":
        return this.days(6)

    def weekly(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, 0).spliceIntoPosition(2, 0).spliceIntoPosition(5, 0)

    def weeklyOn(this, dayOfWeek: Any, timeOfDay: str = "0:0") -> "ScheduledEvent":
        this.dailyAt(timeOfDay)
        return this.days(dayOfWeek)

    def monthly(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, 0).spliceIntoPosition(2, 0).spliceIntoPosition(3, 1)

    def monthlyOn(this, dayOfMonth: int = 1, timeOfDay: str = "0:0") -> "ScheduledEvent":
        this.dailyAt(timeOfDay)
        return this.spliceIntoPosition(3, dayOfMonth)

    def twiceMonthly(this, first: int = 1, second: int = 16, timeOfDay: str = "0:0") -> "ScheduledEvent":
        this.dailyAt(timeOfDay)
        return this.spliceIntoPosition(3, f"{first},{second}")

    def lastDayOfMonth(this, timeOfDay: str = "0:0") -> "ScheduledEvent":
        this.dailyAt(timeOfDay)
        import calendar

        this.when(lambda: this._now().day == calendar.monthrange(this._now().year, this._now().month)[1])
        return this

    def quarterly(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, 0).spliceIntoPosition(2, 0).spliceIntoPosition(3, 1).spliceIntoPosition(4, "1-12/3")

    def quarterlyOn(this, dayOfQuarter: int = 1, timeOfDay: str = "0:0") -> "ScheduledEvent":
        this.dailyAt(timeOfDay)
        return this.spliceIntoPosition(3, dayOfQuarter).spliceIntoPosition(4, "1-12/3")

    def yearly(this) -> "ScheduledEvent":
        return this.spliceIntoPosition(1, 0).spliceIntoPosition(2, 0).spliceIntoPosition(3, 1).spliceIntoPosition(4, 1)

    def yearlyOn(this, month: int = 1, dayOfMonth: int = 1, timeOfDay: str = "0:0") -> "ScheduledEvent":
        this.dailyAt(timeOfDay)
        return this.spliceIntoPosition(3, dayOfMonth).spliceIntoPosition(4, month)

    def timezone(this, name: str) -> "ScheduledEvent":
        this.timezoneName = name
        return this

    # Filters ----------------------------------------------------------------------------------------

    def when(this, callback: Callable[[], Any] | bool) -> "ScheduledEvent":
        this.filters.append(callback if callable(callback) else (lambda value=callback: bool(value)))
        return this

    def skip(this, callback: Callable[[], Any] | bool) -> "ScheduledEvent":
        this.rejects.append(callback if callable(callback) else (lambda value=callback: bool(value)))
        return this

    def between(this, start: str, end: str) -> "ScheduledEvent":
        return this.when(lambda: this._inTimeInterval(start, end))

    def unlessBetween(this, start: str, end: str) -> "ScheduledEvent":
        return this.skip(lambda: this._inTimeInterval(start, end))

    def _inTimeInterval(this, start: str, end: str) -> bool:
        now = this._now()
        current = now.hour * 60 + now.minute
        startMinutes = this._minutesOf(start)
        endMinutes = this._minutesOf(end)
        if endMinutes < startMinutes:
            return current >= startMinutes or current <= endMinutes
        return startMinutes <= current <= endMinutes

    @staticmethod
    def _minutesOf(timeOfDay: str) -> int:
        hour, _colon, minute = timeOfDay.partition(":")
        return int(hour) * 60 + int(minute or 0)

    def environments(this, *names: Any) -> "ScheduledEvent":
        flat: list[str] = []
        for name in names:
            flat.extend(name if isinstance(name, (list, tuple)) else [name])
        this.environmentsList = flat
        return this

    def evenInMaintenanceMode(this) -> "ScheduledEvent":
        this.evenInMaintenance = True
        return this

    def withoutOverlapping(this, expiresAt: int = 1440) -> "ScheduledEvent":
        this.withoutOverlappingFlag = True
        this.expiresAfterMinutes = expiresAt
        return this

    def onOneServer(this) -> "ScheduledEvent":
        this.onOneServerFlag = True
        return this

    def runInBackground(this) -> "ScheduledEvent":
        this.runInBackgroundFlag = True
        return this

    def name(this, name: str) -> "ScheduledEvent":
        this.nameText = name
        return this

    def description(this, text: str) -> "ScheduledEvent":
        return this.name(text)

    def createMutexNameUsing(this, name: str) -> "ScheduledEvent":
        this.mutexNameOverride = name
        return this

    # Hooks and output -------------------------------------------------------------------------------

    def before(this, callback: Callable) -> "ScheduledEvent":
        this.beforeCallbacks.append(_acceptsEvent(callback))
        return this

    def after(this, callback: Callable) -> "ScheduledEvent":
        this.afterCallbacks.append(_acceptsEvent(callback))
        return this

    def then(this, callback: Callable) -> "ScheduledEvent":
        return this.after(callback)

    def onSuccess(this, callback: Callable) -> "ScheduledEvent":
        this.successCallbacks.append(_acceptsEvent(callback))
        return this

    def onFailure(this, callback: Callable) -> "ScheduledEvent":
        this.failureCallbacks.append(_acceptsEvent(callback))
        return this

    def pingBefore(this, url: str) -> "ScheduledEvent":
        return this.before(lambda: _ping(url))

    def thenPing(this, url: str) -> "ScheduledEvent":
        return this.after(lambda: _ping(url))

    def pingOnSuccess(this, url: str) -> "ScheduledEvent":
        return this.onSuccess(lambda: _ping(url))

    def pingOnFailure(this, url: str) -> "ScheduledEvent":
        return this.onFailure(lambda: _ping(url))

    def pingBeforeIf(this, condition: Any, url: str) -> "ScheduledEvent":
        return this.pingBefore(url) if condition else this

    def thenPingIf(this, condition: Any, url: str) -> "ScheduledEvent":
        return this.thenPing(url) if condition else this

    def sendOutputTo(this, path: str, append: bool = False) -> "ScheduledEvent":
        this.outputPath = path
        this.outputAppend = append
        return this

    def appendOutputTo(this, path: str) -> "ScheduledEvent":
        return this.sendOutputTo(path, True)

    def emailOutputTo(this, addresses: str | Iterable[str], onlyIfOutputExists: bool = False) -> "ScheduledEvent":
        this.emailAddresses = [addresses] if isinstance(addresses, str) else list(addresses)
        return this

    def emailWrittenOutputTo(this, addresses: str | Iterable[str]) -> "ScheduledEvent":
        return this.emailOutputTo(addresses, True)

    def emailOutputOnFailure(this, addresses: str | Iterable[str]) -> "ScheduledEvent":
        this.emailOutputTo(addresses)
        this.emailOnlyOnFailure = True
        return this

    def storeOutput(this) -> "ScheduledEvent":
        return this


def _acceptsEvent(callback: Callable) -> Callable:
    import inspect

    try:
        positional = [parameter for parameter in inspect.signature(callback).parameters.values()
                      if parameter.kind in (parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD)]
    except (TypeError, ValueError):
        return lambda event: callback()
    return callback if positional else (lambda event: callback())


def _ping(url: str) -> None:
    try:
        from venom.mail.transports import HttpRequest, sendHttp

        sendHttp(HttpRequest("GET", url, {}, b""))
    except Exception:  # noqa: BLE001
        pass


class CommandEvent(ScheduledEvent):
    """Schedule.command('emails:send', ['--force'])."""

    def __init__(this, schedule: "ScheduleManager", command: str, parameters: Iterable[str] | None = None) -> None:
        this.command = command
        this.parameters = [str(parameter) for parameter in (parameters or [])]
        super().__init__(schedule, " ".join([command, *this.parameters]).strip())

    def execute(this, console: Any = None) -> int:
        from venom_console.output import Output

        buffer = io.StringIO()
        if console is None:
            raise RuntimeError("Scheduled commands need the console application; run them through schedule:run.")
        code = console.call(this.command, this.parameters, Output(buffer, buffer, color=False))
        this.output = buffer.getvalue()
        return int(code or 0)


class CallbackEvent(ScheduledEvent):
    """Schedule.call(callable) and Schedule.job(job)."""

    def __init__(this, schedule: "ScheduleManager", callback: Callable, parameters: dict[str, Any] | None = None, description: str | None = None) -> None:
        this.callback = callback
        this.parameters = dict(parameters or {})
        super().__init__(schedule, description or getattr(callback, "__qualname__", None) or "Closure")

    def execute(this, console: Any = None) -> Any:
        result = this.callback(**this.parameters)
        if result is not None and not isinstance(result, int):
            this.output = str(result)
        if result is False:
            return 1
        return result if isinstance(result, int) and not isinstance(result, bool) else 0


class ExecEvent(ScheduledEvent):
    """Schedule.exec('node script.js')."""

    def __init__(this, schedule: "ScheduleManager", command: str, parameters: Iterable[str] | None = None) -> None:
        this.shellCommand = " ".join([command, *[str(parameter) for parameter in (parameters or [])]])
        super().__init__(schedule, this.shellCommand)

    def execute(this, console: Any = None) -> int:
        completed = subprocess.run(this.shellCommand, shell=True, capture_output=True, text=True)
        this.output = completed.stdout + completed.stderr
        return completed.returncode


class ScheduleManager:
    def __init__(this) -> None:
        this.events: list[ScheduledEvent] = []
        this.timezoneName: str | None = None
        this.backgroundThreads: list[threading.Thread] = []
        this.groupAttributes: list[Callable[[ScheduledEvent], None]] = []

    def clear(this) -> None:
        this.events = []
        this.groupAttributes = []

    def _register(this, event: ScheduledEvent) -> ScheduledEvent:
        for apply in this.groupAttributes:
            apply(event)
        this.events.append(event)
        return event

    def command(this, command: str, parameters: Iterable[str] | None = None) -> CommandEvent:
        return this._register(CommandEvent(this, command, parameters))  # type: ignore[return-value]

    def call(this, callback: Callable, parameters: dict[str, Any] | None = None) -> CallbackEvent:
        return this._register(CallbackEvent(this, callback, parameters))  # type: ignore[return-value]

    def job(this, job: Any, queue: str | None = None, connection: str | None = None) -> CallbackEvent:
        def dispatchJob() -> None:
            from venom.queue import Bus, Queueable

            instance = job() if isinstance(job, type) else job
            if isinstance(instance, Queueable):
                if queue:
                    instance.onQueue(queue)
                if connection:
                    instance.onConnection(connection)
                Bus.dispatch(instance)
            else:
                Bus.dispatchSync(instance) if hasattr(instance, "handle") else instance()

        name = job.__name__ if isinstance(job, type) else type(job).__name__
        return this._register(CallbackEvent(this, dispatchJob, None, f"{type(job).__module__}.{name}" if not isinstance(job, type) else f"{job.__module__}.{name}"))  # type: ignore[return-value]

    def exec(this, command: str, parameters: Iterable[str] | None = None) -> ExecEvent:
        return this._register(ExecEvent(this, command, parameters))  # type: ignore[return-value]

    def group(this, attributes: Callable[[ScheduledEvent], Any], callback: Callable[[], Any]) -> None:
        """Schedule.group(lambda event: event.daily().timezone('Europe/Paris'), lambda: [...])."""
        this.groupAttributes.append(attributes)
        try:
            callback()
        finally:
            this.groupAttributes.pop()

    def timezone(this, name: str) -> "ScheduleManager":
        this.timezoneName = name
        return this

    def useCache(this, store: str) -> "ScheduleManager":
        return this

    def dueEvents(this, now: dt.datetime | None = None) -> list[ScheduledEvent]:
        return [event for event in this.events if event.isDue(now)]

    def waitForBackgroundTasks(this, timeout: float | None = None) -> None:
        for thread in this.backgroundThreads:
            thread.join(timeout)
        this.backgroundThreads = []


class ScheduleFacade:
    manager = ScheduleManager()

    @classmethod
    def command(cls, command: str, parameters: Iterable[str] | None = None) -> CommandEvent:
        return cls.manager.command(command, parameters)

    @classmethod
    def call(cls, callback: Callable, parameters: dict[str, Any] | None = None) -> CallbackEvent:
        return cls.manager.call(callback, parameters)

    @classmethod
    def job(cls, job: Any, queue: str | None = None, connection: str | None = None) -> CallbackEvent:
        return cls.manager.job(job, queue, connection)

    @classmethod
    def exec(cls, command: str, parameters: Iterable[str] | None = None) -> ExecEvent:
        return cls.manager.exec(command, parameters)

    @classmethod
    def group(cls, attributes: Callable[[ScheduledEvent], Any], callback: Callable[[], Any]) -> None:
        cls.manager.group(attributes, callback)

    @classmethod
    def timezone(cls, name: str) -> ScheduleManager:
        return cls.manager.timezone(name)

    @classmethod
    def useCache(cls, store: str) -> ScheduleManager:
        return cls.manager.useCache(store)

    @classmethod
    def events(cls) -> list[ScheduledEvent]:
        return list(cls.manager.events)

    @classmethod
    def dueEvents(cls, now: dt.datetime | None = None) -> list[ScheduledEvent]:
        return cls.manager.dueEvents(now)

    @classmethod
    def clear(cls) -> None:
        cls.manager.clear()


Schedule = ScheduleFacade


def bootSchedule(app: Any) -> None:
    from venom.support.config import config

    Schedule.manager.clear()
    Schedule.manager.timezoneName = config("app.schedule_timezone") or None


__all__ = ["CallbackEvent", "CommandEvent", "CronExpression", "ExecEvent", "Schedule", "ScheduleFacade", "ScheduleManager", "ScheduledEvent", "bootSchedule"]


def _downForMaintenance() -> bool:
    """`venom down` skips scheduled tasks, except those marked evenInMaintenanceMode()."""
    from venom.foundation import application

    current = application._current
    return current is not None and current.isDownForMaintenance()

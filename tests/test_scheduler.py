"""The scheduler: cron matching, Laravel's frequency API, filters, hooks, mutexes, routes/console.py loading,
closure commands, schedule:run, schedule:list and schedule:test."""

import datetime as dt

from piravel.console.scheduling import CronExpression, Schedule, ScheduleManager
from piravel.foundation.application import Application


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_cron_expressions_match_and_predict():
    daily = CronExpression("0 0 * * *")
    assert daily.isDue(dt.datetime(2026, 12, 9, 0, 0))
    assert not daily.isDue(dt.datetime(2026, 12, 9, 0, 1))
    assert CronExpression("*/15 * * * *").isDue(dt.datetime(2026, 12, 9, 10, 45))
    assert not CronExpression("*/15 * * * *").isDue(dt.datetime(2026, 12, 9, 10, 50))
    weekdaysAtNine = CronExpression("0 9 * * 1-5")
    assert weekdaysAtNine.isDue(dt.datetime(2026, 12, 9, 9, 0))  # a Wednesday
    assert not weekdaysAtNine.isDue(dt.datetime(2026, 12, 13, 9, 0))  # a Sunday
    assert CronExpression("0 0 * * 7").isDue(dt.datetime(2026, 12, 13, 0, 0))
    assert daily.nextRunDate(dt.datetime(2026, 12, 9, 13, 30)) == dt.datetime(2026, 12, 10, 0, 0)
    assert CronExpression("30 8 1 * *").nextRunDate(dt.datetime(2026, 12, 9)) == dt.datetime(2027, 1, 1, 8, 30)


def test_frequency_api_builds_laravel_expressions():
    schedule = ScheduleManager()
    event = lambda: schedule.call(lambda: None)  # noqa: E731
    assert event().everyMinute().getExpression() == "* * * * *"
    assert event().everyFiveMinutes().getExpression() == "*/5 * * * *"
    assert event().everyThirtyMinutes().getExpression() == "0,30 * * * *"
    assert event().hourlyAt(17).getExpression() == "17 * * * *"
    assert event().everyTwoHours().getExpression() == "0 */2 * * *"
    assert event().daily().getExpression() == "0 0 * * *"
    assert event().dailyAt("13:05").getExpression() == "5 13 * * *"
    assert event().twiceDaily(1, 13).getExpression() == "0 1,13 * * *"
    assert event().weekly().getExpression() == "0 0 * * 0"
    assert event().weeklyOn(1, "8:00").getExpression() == "0 8 * * 1"
    assert event().monthlyOn(4, "15:00").getExpression() == "0 15 4 * *"
    assert event().quarterly().getExpression() == "0 0 1 1-12/3 *"
    assert event().yearlyOn(6, 1, "17:00").getExpression() == "0 17 1 6 *"
    assert event().daily().weekdays().getExpression() == "0 0 * * 1-5"
    assert event().hourly().days("monday", "friday").getExpression() == "0 * * * 1,5"
    assert event().cron("5 4 * * *").getExpression() == "5 4 * * *"
    assert len(schedule.events) == 16


def test_filters_decide_whether_a_due_event_runs(project):
    Application(project).boot()
    schedule = ScheduleManager()
    midnight = dt.datetime(2026, 12, 9, 0, 0)
    assert schedule.call(lambda: None).daily().isDue(midnight)
    assert not schedule.call(lambda: None).daily().when(lambda: False).isDue(midnight)
    assert not schedule.call(lambda: None).daily().skip(True).isDue(midnight)
    assert schedule.call(lambda: None).daily().environments("testing").isDue(midnight)
    assert not schedule.call(lambda: None).daily().environments("production").isDue(midnight)
    assert not schedule.call(lambda: None).hourly().isDue(dt.datetime(2026, 12, 9, 0, 30))


def test_hooks_output_and_mutexes(project, tmp_path):
    Application(project).boot()
    schedule = ScheduleManager()
    seen = []
    event = (schedule.call(lambda: "report written").name("report")
             .before(lambda: seen.append("before")).after(lambda: seen.append("after"))
             .onSuccess(lambda: seen.append("success")).onFailure(lambda: seen.append("failure"))
             .sendOutputTo(str(tmp_path / "out" / "report.log")))
    event.run()
    assert seen == ["before", "after", "success"]
    assert event.exitCode == 0
    assert (tmp_path / "out" / "report.log").read_text(encoding="utf-8") == "report written"

    failing = schedule.call(lambda: 1 / 0).onFailure(lambda scheduled: seen.append(type(scheduled.exception).__name__))
    failing.run()
    assert seen[-1] == "ZeroDivisionError" and failing.exitCode == 1

    guarded = schedule.call(lambda: seen.append("ran")).withoutOverlapping()
    assert guarded._acquireMutex()  # another process holds the lock
    guarded.run()
    assert "ran" not in seen
    guarded._releaseMutex()
    guarded.run()
    assert seen[-1] == "ran"


def test_console_routes_register_closure_commands_and_the_schedule(project, console):
    write(project, "routes/console.py", """
from piravel import Artisan, Schedule

Artisan.command('inspire', lambda command: command.info('Keep calm and ship.'))

Schedule.command('inspire').everyMinute().name('inspiring')
Schedule.call(lambda: open('ticks.txt', 'a').write('tick')).daily().name('nightly')
Schedule.exec('echo hello').weekly().when(False)
""")
    from piravel.console.project import registerProjectCommands

    app, stdout, stderr = console
    registerProjectCommands(app)
    assert app.has("inspire")
    code, out, _err = run(console, "inspire")
    assert code == 0 and "Keep calm and ship." in out

    Application(project).boot()
    events = Schedule.events()
    assert [event.getSummaryForDisplay() for event in events] == ["inspiring", "nightly", "echo hello"]

    code, out, _err = run(console, "schedule:list")
    assert code == 0
    assert "* * * * *" in out and "inspiring" in out and "0 0 * * 0" in out

    code, out, _err = run(console, "schedule:run")
    assert code == 0
    assert "Running [inspiring]" in out and "DONE" in out
    assert "Running [nightly]" not in out or (dt.datetime.now().hour == 0 and dt.datetime.now().minute == 0)
    assert "Running [echo hello]" not in out

    code, out, _err = run(console, "schedule:test", "--name=inspiring")
    assert code == 0 and "Keep calm and ship." in out and "inspiring DONE" in out

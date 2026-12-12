"""Concurrency: run several pieces of work at the same time and collect what each returned.

    users, orders = Concurrency.run([
        lambda: DB.table('users').count(),
        lambda: DB.table('orders').count(),
    ])

    totals = Concurrency.run({'users': countUsers, 'orders': countOrders})   # a dict in, a dict out

    Concurrency.defer([lambda: Metrics.report('users'), lambda: Metrics.report('orders')])

Three drivers, chosen with Concurrency.driver(name) or config/concurrency.py:

    thread    threads in this process. The default: best for work that waits (queries, HTTP calls).
    process   one Python process per task, for work that keeps a CPU busy. The tasks must be
              functions defined at the top of a module, because they are sent to another process;
              a lambda cannot be sent.
    sync      one after another, in order. Useful in tests.
"""

from __future__ import annotations

import contextvars
import pickle
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any, Callable


class ConcurrencyDriver:
    name = ""

    def runTasks(this, tasks: list[Callable[[], Any]]) -> list[Any]:
        raise NotImplementedError

    def run(this, tasks: Any) -> Any:
        """Run every task and return what each returned: a list for a list, a dict for a dict.
        One callable is run as a list of one. The first error is raised after all have finished."""
        if callable(tasks):
            tasks = [tasks]
        if isinstance(tasks, dict):
            names = list(tasks.keys())
            return dict(zip(names, this.runTasks([tasks[name] for name in names])))
        return this.runTasks(list(tasks))

    def defer(this, tasks: Any) -> "DeferredTasks":
        """Run the tasks in the background and do not wait for them."""
        if callable(tasks):
            tasks = [tasks]
        pending = list(tasks.values()) if isinstance(tasks, dict) else list(tasks)
        return DeferredTasks(this, pending)


class SyncDriver(ConcurrencyDriver):
    name = "sync"

    def runTasks(this, tasks: list[Callable[[], Any]]) -> list[Any]:
        return [task() for task in tasks]


class ThreadDriver(ConcurrencyDriver):
    name = "thread"

    def __init__(this, workers: int | None = None) -> None:
        this.workers = workers

    def runTasks(this, tasks: list[Callable[[], Any]]) -> list[Any]:
        if not tasks:
            return []
        with ThreadPoolExecutor(max_workers=this.workers or len(tasks)) as executor:
            # Each task sees the request it was started from: the session, the user, the database
            futures = [executor.submit(contextvars.copy_context().run, task) for task in tasks]
            return [future.result() for future in futures]


class ProcessDriver(ConcurrencyDriver):
    name = "process"

    def __init__(this, workers: int | None = None) -> None:
        this.workers = workers

    def runTasks(this, tasks: list[Callable[[], Any]]) -> list[Any]:
        if not tasks:
            return []
        for task in tasks:
            try:
                pickle.dumps(task)
            except Exception as problem:       # noqa: BLE001 - any failure means it cannot be sent
                raise TypeError(
                    "The process driver sends each task to another Python process, so a task must be a "
                    "function defined at the top of a module. A lambda or a nested function cannot be "
                    "sent. Use a named function, or Concurrency.driver('thread')."
                ) from problem
        with ProcessPoolExecutor(max_workers=this.workers or min(len(tasks), 8)) as executor:
            futures = [executor.submit(task) for task in tasks]
            return [future.result() for future in futures]


class DeferredTasks:
    """Work started by Concurrency.defer(). It runs on its own; join() waits for it in a test."""

    def __init__(this, driver: ConcurrencyDriver, tasks: list[Callable[[], Any]]) -> None:
        this.errors: list[BaseException] = []
        this._thread = threading.Thread(target=contextvars.copy_context().run, args=(this._work, driver, tasks),
                                        daemon=True)
        this._thread.start()

    def _work(this, driver: ConcurrencyDriver, tasks: list[Callable[[], Any]]) -> None:
        try:
            driver.runTasks(tasks)
        except BaseException as problem:       # noqa: BLE001 - reported, never raised in the caller
            this.errors.append(problem)
            try:
                from venom.support.helpers import report

                report(problem)
            except Exception:                  # noqa: BLE001 - reporting must not raise here
                pass

    def join(this, timeout: float | None = None) -> "DeferredTasks":
        this._thread.join(timeout)
        return this

    def done(this) -> bool:
        return not this._thread.is_alive()


class ConcurrencyManager:
    """The object behind `Concurrency`."""

    def __init__(this) -> None:
        this._creators: dict[str, Callable[[dict[str, Any]], ConcurrencyDriver]] = {
            "thread": lambda settings: ThreadDriver(settings.get("workers")),
            "process": lambda settings: ProcessDriver(settings.get("workers")),
            "sync": lambda settings: SyncDriver(),
        }
        this._default: str | None = None

    def _settings(this) -> dict[str, Any]:
        try:
            from venom.support.config import config

            settings = config("concurrency")
            return dict(settings) if isinstance(settings, dict) else {}
        except Exception:                      # noqa: BLE001 - no application booted
            return {}

    def getDefaultDriver(this) -> str:
        return this._default or str(this._settings().get("default") or "thread")

    def setDefaultDriver(this, name: str) -> None:
        this._default = name

    def driver(this, name: str | None = None) -> ConcurrencyDriver:
        name = name or this.getDefaultDriver()
        if name in ("fork", "processes"):
            name = "process"
        if name in ("threads",):
            name = "thread"
        if name not in this._creators:
            raise ValueError(f"Unsupported concurrency driver [{name}]. Use thread, process or sync, "
                             f"or register one with Concurrency.extend('{name}', factory).")
        return this._creators[name](this._settings())

    def extend(this, name: str, creator: Callable[[dict[str, Any]], ConcurrencyDriver]) -> None:
        this._creators[name] = creator

    def run(this, tasks: Any) -> Any:
        return this.driver().run(tasks)

    def defer(this, tasks: Any) -> DeferredTasks:
        return this.driver().defer(tasks)

    def fake(this) -> None:
        """In a test: run every task in order, in this thread."""
        this._default = "sync"

    def flush(this) -> None:
        this._default = None


Concurrency = ConcurrencyManager()

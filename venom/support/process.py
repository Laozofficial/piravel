"""Process: run other programs.

    result = Process.run('git status')
    result.successful()          # True when the exit code is 0
    result.output()              # what it printed
    result.errorOutput()
    result.throw()               # raise ProcessFailedException when it failed

    Process.path('/srv/app').timeout(120).env({'APP_ENV': 'testing'}).run(['pytest', '-q'])

    running = Process.start('python build.py')       # does not wait
    while running.running():
        print(running.latestOutput())
    result = running.wait()

    first, second = Process.concurrently(lambda pool: [pool.command('ls'), pool.command('whoami')])
    Process.pipe(lambda pipe: [pipe.command('cat words.txt'), pipe.command('sort')])

A string runs through the shell, so pipes and wildcards work; a list is run as written, with no
shell, which is the safe choice when any part comes from a visitor.

In a test, no program runs:

    Process.fake({'git *': Process.result('on branch main')})
    Process.assertRan('git status')
"""

from __future__ import annotations

import fnmatch
import os
import signal as signals
import subprocess
import threading
import time
from typing import Any, Callable


class ProcessFailedException(RuntimeError):
    def __init__(this, result: "ProcessResult") -> None:
        this.result = result
        detail = result.errorOutput().strip() or result.output().strip()
        super().__init__(f"The command [{result.command()}] failed with exit code {result.exitCode()}."
                         + (f"\n{detail}" if detail else ""))


class ProcessTimedOutException(RuntimeError):
    def __init__(this, command: Any, seconds: float, result: "ProcessResult | None" = None) -> None:
        this.result = result
        super().__init__(f"The command [{_commandText(command)}] ran longer than {seconds:g} seconds.")


class ProcessResult:
    def __init__(this, command: Any, exitCode: int, output: str = "", errorOutput: str = "") -> None:
        this._command = command
        this._exitCode = int(exitCode)
        this._output = output
        this._errorOutput = errorOutput

    def command(this) -> str:
        return _commandText(this._command)

    def successful(this) -> bool:
        return this._exitCode == 0

    def failed(this) -> bool:
        return this._exitCode != 0

    def exitCode(this) -> int:
        return this._exitCode

    def output(this) -> str:
        return this._output

    def errorOutput(this) -> str:
        return this._errorOutput

    def seeInOutput(this, text: str) -> bool:
        return text in this._output

    def seeInErrorOutput(this, text: str) -> bool:
        return text in this._errorOutput

    def throw(this, callback: Callable[["ProcessResult", ProcessFailedException], Any] | None = None) -> "ProcessResult":
        if this.failed():
            error = ProcessFailedException(this)
            if callback is not None:
                callback(this, error)
            raise error
        return this

    def throwIf(this, condition: Any, callback: Callable[..., Any] | None = None) -> "ProcessResult":
        return this.throw(callback) if condition else this

    def __repr__(this) -> str:
        return f"ProcessResult(command={this.command()!r}, exitCode={this._exitCode})"


class InvokedProcess:
    """A program started with Process.start(): it runs while your code carries on."""

    def __init__(this, pending: "PendingProcess", command: Any, handle: subprocess.Popen,
                 onOutput: Callable[[str, str], Any] | None) -> None:
        this._pending = pending
        this._command = command
        this._handle = handle
        this._onOutput = onOutput
        this._output: list[str] = []
        this._errorOutput: list[str] = []
        this._outputRead = 0
        this._errorRead = 0
        this._started = time.monotonic()
        this._timedOut = False
        this._readers = [
            threading.Thread(target=this._read, args=(handle.stdout, this._output, "out"), daemon=True),
            threading.Thread(target=this._read, args=(handle.stderr, this._errorOutput, "err"), daemon=True),
        ]
        for reader in this._readers:
            reader.start()

    def _read(this, stream: Any, into: list[str], kind: str) -> None:
        if stream is None:
            return
        for line in iter(stream.readline, ""):
            into.append(line)
            if this._onOutput is not None:
                this._onOutput(kind, line)
        stream.close()

    def id(this) -> int:
        return this._handle.pid

    def command(this) -> str:
        return _commandText(this._command)

    def running(this) -> bool:
        this._enforceTimeout()
        return this._handle.poll() is None

    def signal(this, number: int) -> "InvokedProcess":
        this._handle.send_signal(number)
        return this

    def stop(this, timeout: float = 10) -> "InvokedProcess":
        """Ask the program to end, and end it by force when it has not within the timeout."""
        if this._handle.poll() is None:
            this._handle.terminate()
            try:
                this._handle.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                this._handle.kill()
        return this

    def kill(this) -> "InvokedProcess":
        if this._handle.poll() is None:
            this._handle.kill()
        return this

    def output(this) -> str:
        return "".join(this._output)

    def errorOutput(this) -> str:
        return "".join(this._errorOutput)

    def latestOutput(this) -> str:
        """What the program printed since the last time this was asked."""
        fresh = this._output[this._outputRead:]
        this._outputRead += len(fresh)
        return "".join(fresh)

    def latestErrorOutput(this) -> str:
        fresh = this._errorOutput[this._errorRead:]
        this._errorRead += len(fresh)
        return "".join(fresh)

    def _enforceTimeout(this) -> None:
        limit = this._pending._timeout
        if limit and this._handle.poll() is None and time.monotonic() - this._started > limit:
            this._timedOut = True
            this._handle.kill()

    def wait(this, onOutput: Callable[[str, str], Any] | None = None) -> ProcessResult:
        if onOutput is not None:
            this._onOutput = onOutput
        limit = this._pending._timeout
        while this._handle.poll() is None:
            if limit and time.monotonic() - this._started > limit:
                this._timedOut = True
                this._handle.kill()
                break
            time.sleep(0.01)
        this._handle.wait()
        for reader in this._readers:
            reader.join(timeout=5)
        result = ProcessResult(this._command, this._handle.returncode, this.output(), this.errorOutput())
        if this._timedOut:
            raise ProcessTimedOutException(this._command, limit, result)
        return result


class FakeInvokedProcess:
    """What Process.start() returns while Process.fake() is on."""

    def __init__(this, command: Any, result: ProcessResult) -> None:
        this._command = command
        this._result = result
        this._read = False

    def id(this) -> int:
        return 0

    def command(this) -> str:
        return _commandText(this._command)

    def running(this) -> bool:
        return False

    def signal(this, number: int) -> "FakeInvokedProcess":
        return this

    def stop(this, timeout: float = 10) -> "FakeInvokedProcess":
        return this

    def kill(this) -> "FakeInvokedProcess":
        return this

    def output(this) -> str:
        return this._result.output()

    def errorOutput(this) -> str:
        return this._result.errorOutput()

    def latestOutput(this) -> str:
        fresh = "" if this._read else this._result.output()
        this._read = True
        return fresh

    def latestErrorOutput(this) -> str:
        return ""

    def wait(this, onOutput: Callable[[str, str], Any] | None = None) -> ProcessResult:
        if onOutput is not None and this._result.output():
            onOutput("out", this._result.output())
        return this._result


class PendingProcess:
    """A program that is being described and has not started: Process.path(...).timeout(...)."""

    def __init__(this, factory: "ProcessFactory") -> None:
        this._factory = factory
        this._command: Any = None
        this._path: str | None = None
        this._timeout: float | None = 60
        this._environment: dict[str, Any] = {}
        this._input: Any = None
        this._quietly = False
        this._name: Any = None

    def command(this, command: Any) -> "PendingProcess":
        this._command = command
        return this

    def path(this, path: Any) -> "PendingProcess":
        this._path = str(path)
        return this

    def timeout(this, seconds: float) -> "PendingProcess":
        this._timeout = float(seconds)
        return this

    def forever(this) -> "PendingProcess":
        """No time limit."""
        this._timeout = None
        return this

    def env(this, environment: dict[str, Any]) -> "PendingProcess":
        """Extra environment variables. A value of False removes an inherited variable."""
        this._environment.update(environment)
        return this

    def input(this, text: Any) -> "PendingProcess":
        this._input = text
        return this

    def quietly(this) -> "PendingProcess":
        """Do not keep what the program prints."""
        this._quietly = True
        return this

    def as_(this, name: Any) -> "PendingProcess":
        """A name for this program inside a pool: the results can then be read by that name."""
        this._name = name
        return this

    def _environmentForRun(this) -> dict[str, str]:
        environment = dict(os.environ)
        for name, value in this._environment.items():
            if value is False or value is None:
                environment.pop(name, None)
            else:
                environment[name] = str(value)
        return environment

    def _open(this, command: Any, feedInput: bool) -> subprocess.Popen:
        return subprocess.Popen(
            command, shell=isinstance(command, str), cwd=this._path, env=this._environmentForRun(),
            stdin=subprocess.PIPE if feedInput else subprocess.DEVNULL,
            stdout=subprocess.DEVNULL if this._quietly else subprocess.PIPE,
            stderr=subprocess.DEVNULL if this._quietly else subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )

    def start(this, command: Any = None, onOutput: Callable[[str, str], Any] | None = None) -> Any:
        command = command if command is not None else this._command
        if command is None:
            raise ValueError("No command given. Write Process.start('ls') or Process.command('ls').start().")
        faked = this._factory._fakeResultFor(this, command)
        if faked is not None:
            return FakeInvokedProcess(command, faked)
        handle = this._open(command, feedInput=this._input is not None)
        if this._input is not None and handle.stdin is not None:
            text = this._input if isinstance(this._input, str) else bytes(this._input).decode("utf-8", "replace")

            def feed() -> None:
                try:
                    handle.stdin.write(text)
                    handle.stdin.close()
                except OSError:
                    pass

            threading.Thread(target=feed, daemon=True).start()
        return InvokedProcess(this, command, handle, onOutput)

    def run(this, command: Any = None, onOutput: Callable[[str, str], Any] | None = None) -> ProcessResult:
        return this.start(command, onOutput).wait()


class Pool:
    """Several programs at once: Process.pool(lambda pool: [...]).start().wait()."""

    def __init__(this, factory: "ProcessFactory", describe: Callable[["Pool"], Any]) -> None:
        this._factory = factory
        this._pending: list[PendingProcess] = []
        describe(this)

    def command(this, command: Any) -> PendingProcess:
        pending = PendingProcess(this._factory).command(command)
        this._pending.append(pending)
        return pending

    def path(this, path: Any) -> PendingProcess:
        pending = PendingProcess(this._factory).path(path)
        this._pending.append(pending)
        return pending

    def as_(this, name: Any) -> PendingProcess:
        pending = PendingProcess(this._factory).as_(name)
        this._pending.append(pending)
        return pending

    def start(this, onOutput: Callable[[str, str, Any], Any] | None = None) -> "InvokedPool":
        invoked: dict[Any, Any] = {}
        for position, pending in enumerate(this._pending):
            key = pending._name if pending._name is not None else position
            listener = (lambda kind, line, key=key: onOutput(kind, line, key)) if onOutput else None
            invoked[key] = pending.start(onOutput=listener)
        return InvokedPool(invoked)

    def run(this) -> "ProcessPoolResults":
        return this.start().wait()


class InvokedPool:
    def __init__(this, invoked: dict[Any, Any]) -> None:
        this._invoked = invoked

    def running(this) -> list[Any]:
        return [process for process in this._invoked.values() if process.running()]

    def signal(this, number: int) -> "InvokedPool":
        for process in this.running():
            process.signal(number)
        return this

    def stop(this, timeout: float = 10) -> "InvokedPool":
        for process in this._invoked.values():
            process.stop(timeout)
        return this

    def wait(this) -> "ProcessPoolResults":
        return ProcessPoolResults({key: process.wait() for key, process in this._invoked.items()})


class ProcessPoolResults:
    """The results of a pool, read by position or by the name given with as_()."""

    def __init__(this, results: dict[Any, ProcessResult]) -> None:
        this._results = results

    def __getitem__(this, key: Any) -> ProcessResult:
        return this._results[key]

    def __iter__(this) -> Any:
        return iter(this._results.values())

    def __len__(this) -> int:
        return len(this._results)

    def collect(this) -> Any:
        from venom.support.collection import Collection

        return Collection(list(this._results.values()))

    def successful(this) -> bool:
        return all(result.successful() for result in this._results.values())

    def failed(this) -> bool:
        return not this.successful()


class Pipe:
    """Programs in a row, each reading what the one before it printed."""

    def __init__(this, factory: "ProcessFactory", describe: Any) -> None:
        this._factory = factory
        this._pending: list[PendingProcess] = []
        if callable(describe):
            describe(this)
        else:
            for command in describe:
                this.command(command)

    def command(this, command: Any) -> PendingProcess:
        pending = PendingProcess(this._factory).command(command)
        this._pending.append(pending)
        return pending

    def run(this, onOutput: Callable[[str, str], Any] | None = None) -> ProcessResult:
        result: ProcessResult | None = None
        for pending in this._pending:
            if result is not None:
                if result.failed():
                    return result
                pending.input(result.output())
            result = pending.run(onOutput=onOutput)
        if result is None:
            raise ValueError("The pipe has no commands.")
        return result


class ProcessFactory:
    """The object behind `Process`. Every call starts a fresh description of one program."""

    def __init__(this) -> None:
        this._faking = False
        this._fakes: list[tuple[str, Any]] = []
        this._recorded: list[tuple[PendingProcess, Any]] = []
        this._preventStray = False

    # Describing and running -------------------------------------------------------------------------

    def newPendingProcess(this) -> PendingProcess:
        return PendingProcess(this)

    def command(this, command: Any) -> PendingProcess:
        return PendingProcess(this).command(command)

    def path(this, path: Any) -> PendingProcess:
        return PendingProcess(this).path(path)

    def timeout(this, seconds: float) -> PendingProcess:
        return PendingProcess(this).timeout(seconds)

    def forever(this) -> PendingProcess:
        return PendingProcess(this).forever()

    def env(this, environment: dict[str, Any]) -> PendingProcess:
        return PendingProcess(this).env(environment)

    def input(this, text: Any) -> PendingProcess:
        return PendingProcess(this).input(text)

    def quietly(this) -> PendingProcess:
        return PendingProcess(this).quietly()

    def run(this, command: Any, onOutput: Callable[[str, str], Any] | None = None) -> ProcessResult:
        return PendingProcess(this).run(command, onOutput)

    def start(this, command: Any, onOutput: Callable[[str, str], Any] | None = None) -> Any:
        return PendingProcess(this).start(command, onOutput)

    def pool(this, describe: Callable[[Pool], Any]) -> Pool:
        return Pool(this, describe)

    def concurrently(this, describe: Callable[[Pool], Any]) -> ProcessPoolResults:
        """Start every program of the pool and wait for all of them."""
        return Pool(this, describe).start().wait()

    def pipe(this, describe: Any, onOutput: Callable[[str, str], Any] | None = None) -> ProcessResult:
        return Pipe(this, describe).run(onOutput)

    # Testing ----------------------------------------------------------------------------------------

    def result(this, output: Any = "", errorOutput: Any = "", exitCode: int = 0) -> ProcessResult:
        """A made-up result for Process.fake()."""
        return ProcessResult("", exitCode, _linesText(output), _linesText(errorOutput))

    def fake(this, fakes: Any = None) -> "ProcessFactory":
        """Run no program. With no argument every command succeeds and prints nothing. A dict maps
        a command pattern (* matches anything) to a result, a string, an exit code or a callback."""
        this._faking = True
        this._recorded = []
        if fakes is None:
            this._fakes.append(("*", this.result()))
        elif callable(fakes):
            this._fakes.append(("*", fakes))
        else:
            for pattern, answer in dict(fakes).items():
                this._fakes.append((pattern, answer))
        return this

    def preventStrayProcesses(this, prevent: bool = True) -> "ProcessFactory":
        """While faking, raise when a command has no fake instead of running it for real."""
        this._preventStray = prevent
        return this

    def isFaking(this) -> bool:
        return this._faking

    def flushFakes(this) -> None:
        this._faking = False
        this._fakes = []
        this._recorded = []
        this._preventStray = False

    def _fakeResultFor(this, pending: PendingProcess, command: Any) -> ProcessResult | None:
        if not this._faking:
            return None
        text = _commandText(command)
        for pattern, answer in this._fakes:
            if pattern != "*" and not fnmatch.fnmatchcase(text, pattern):
                continue
            pending._command = command
            this._recorded.append((pending, command))
            if callable(answer):
                answer = answer(pending)
            if isinstance(answer, ProcessResult):
                return ProcessResult(command, answer.exitCode(), answer.output(), answer.errorOutput())
            if isinstance(answer, bool):
                return ProcessResult(command, 0 if answer else 1)
            if isinstance(answer, int):
                return ProcessResult(command, answer)
            return ProcessResult(command, 0, _linesText(answer))
        if this._preventStray:
            raise RuntimeError(f"Attempted process [{text}] without a matching fake.")
        return None

    def recorded(this) -> list[str]:
        return [_commandText(command) for _, command in this._recorded]

    def _matches(this, expected: Any) -> list[tuple[PendingProcess, Any]]:
        if callable(expected):
            return [(pending, command) for pending, command in this._recorded if expected(pending)]
        return [(pending, command) for pending, command in this._recorded
                if fnmatch.fnmatchcase(_commandText(command), _commandText(expected))]

    def assertRan(this, expected: Any) -> None:
        assert this._matches(expected), \
            f"An expected process was not run: {_describe(expected)}. Ran: {this.recorded()}"

    def assertRanTimes(this, expected: Any, times: int = 1) -> None:
        count = len(this._matches(expected))
        assert count == times, f"Expected {_describe(expected)} to run {times} time(s), it ran {count} time(s)."

    def assertDidntRun(this, expected: Any) -> None:
        assert not this._matches(expected), f"An unexpected process was run: {_describe(expected)}."

    def assertNotRan(this, expected: Any) -> None:
        this.assertDidntRun(expected)

    def assertNothingRan(this) -> None:
        assert not this._recorded, f"Expected no process to run. Ran: {this.recorded()}"


def _commandText(command: Any) -> str:
    if isinstance(command, (list, tuple)):
        return " ".join(str(part) for part in command)
    return "" if command is None else str(command)


def _linesText(output: Any) -> str:
    if isinstance(output, (list, tuple)):
        return "".join(str(line) + "\n" for line in output)
    return "" if output is None else str(output)


def _describe(expected: Any) -> str:
    return "a process matching the callback" if callable(expected) else f"[{_commandText(expected)}]"


Process = ProcessFactory()

# The signal numbers a caller is most likely to send with InvokedProcess.signal()
SIGTERM = signals.SIGTERM
SIGINT = signals.SIGINT

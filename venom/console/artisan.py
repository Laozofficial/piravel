"""The Artisan facade: closure commands in routes/console.py, and running commands from code.

    Artisan.command('inspire', lambda command: command.comment('...'))

    exitCode = Artisan.call('mail:send', {'user': 1, '--queue': 'default'})
    Artisan.call('mail:send 1 --queue=default')
    Artisan.output()                         # what the last call printed
    Artisan.queue('mail:send', {'user': 1})  # run it on the queue instead

Closure commands are collected here and turned into real commands when the
console boots inside a project.
"""

from __future__ import annotations

import io
import shlex
from typing import Any, Callable

from venom.console import Command
from venom.queue import Job


class ClosureCommand(Command):
    closure: Callable[..., Any]
    purpose: str = ""

    def handle(this) -> Any:
        return this.closure(this)


def commandArguments(command: str, parameters: Any = None) -> list[str]:
    """Turn Artisan.call's arguments into argv: a full command line, or a name plus a dict
    ({'user': 1, '--queue': 'default', '--force': True}) or a list of raw arguments."""
    argv = shlex.split(command, posix=True) if parameters is None else [command]
    if parameters is None:
        return argv
    if isinstance(parameters, (list, tuple)):
        return argv + [str(item) for item in parameters]
    for key, value in dict(parameters).items():
        key = str(key)
        if key.startswith("-"):
            if value is True:
                argv.append(key)
            elif value in (False, None):
                continue
            elif isinstance(value, (list, tuple)):
                argv.extend(f"{key}={item}" for item in value)
            else:
                argv.append(f"{key}={value}")
        elif isinstance(value, (list, tuple)):
            argv.extend(str(item) for item in value)
        elif value is not None:
            argv.append(str(value))
    return argv


class QueuedCommand(Job):
    """The job Artisan.queue() pushes: it runs the command through Artisan.call on the worker."""

    def __init__(this, command: str, parameters: Any = None) -> None:
        this.command = command
        this.parameters = parameters

    def displayName(this) -> str:
        return f"artisan {this.command}"

    def handle(this) -> Any:
        return Artisan.call(this.command, this.parameters)


class Artisan:
    closures: list[type[ClosureCommand]] = []
    lastOutput: str = ""
    # Depth of Artisan.call currently running: commands then reuse the booted application
    callDepth: int = 0
    _application: Any = None

    @classmethod
    def command(cls, signature: str, closure: Callable[..., Any] | None = None) -> Any:
        """Register a closure command. Without a closure it is a decorator:

            @Artisan.command('mail:send {user}')
            def sendMail(command, user): ...
        """
        if closure is None:
            def register(function: Callable[..., Any]) -> Callable[..., Any]:
                cls.command(signature, function)
                return function

            return register
        commandName = signature.split(" ")[0].split("{")[0].strip()
        className = "Closure_" + "".join(part.title() for part in commandName.replace(":", "_").split("_"))
        commandClass = type(className, (ClosureCommand,), {
            "signature": signature,
            "closure": staticmethod(closure),
        })
        cls.closures.append(commandClass)
        return commandClass

    @classmethod
    def reset(cls) -> None:
        cls.closures = []

    # Running commands from code ---------------------------------------------------------------------

    @classmethod
    def useApplication(cls, application: Any) -> None:
        """Run calls through this console application (tests), instead of discovering every command."""
        cls._application = application

    @classmethod
    def console(cls) -> Any:
        if cls._application is not None:
            return cls._application
        from venom_console import Application as ConsoleApplication

        return ConsoleApplication("Venom").discover()

    @classmethod
    def call(cls, command: str, parameters: Any = None, output: Any = None) -> int:
        """Run a command and return its exit code. Its output is kept for Artisan.output()."""
        from venom_console.output import Output

        argv = commandArguments(command, parameters)
        stream = io.StringIO()
        target = output if output is not None else Output(stream, stream, color=False)
        cls.callDepth += 1
        try:
            code = cls.console().call(argv[0], argv[1:], output=target)
        finally:
            cls.callDepth -= 1
            cls.lastOutput = stream.getvalue() if output is None else ""
        return code

    @classmethod
    def output(cls) -> str:
        return cls.lastOutput

    @classmethod
    def queue(cls, command: str, parameters: Any = None) -> Any:
        """Run the command on the queue: Artisan.queue('mail:send', {'user': 1}).onQueue('commands')."""
        return QueuedCommand.dispatch(command, parameters)

    @classmethod
    def all(cls) -> dict[str, Any]:
        return cls.console().commands()

    @classmethod
    def has(cls, name: str) -> bool:
        return cls.console().has(name)

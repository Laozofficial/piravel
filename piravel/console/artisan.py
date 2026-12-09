"""The Artisan facade for closure commands in routes/console.py.

    Artisan.command('inspire', lambda command: command.comment('...'))

Closure commands are collected here and turned into real commands when the
console boots inside a project.
"""

from __future__ import annotations

from typing import Any, Callable

from piravel.console import Command


class ClosureCommand(Command):
    closure: Callable[..., Any]
    purpose: str = ""

    def handle(this) -> Any:
        return this.closure(this)


class Artisan:
    closures: list[type[ClosureCommand]] = []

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

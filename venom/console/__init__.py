"""Venom's console layer.

The command framework itself lives in the venom-console package
(https://github.com/Laozofficial/venom-console), Venom's illuminate/console.
This module re-exports it so application code writes `from venom import Command`
and never has to know which repository a class comes from. Venom's Command adds
the prompts and progress bar of venom.console.prompts to it.

The framework contributes its own commands (serve, migrate, make:*) through the
`venom.commands` entry point group declared in pyproject.toml.
"""

from venom_console import Application, Signature
from venom_console import Command as ConsoleCommand

from venom.console.prompts import InteractsWithIO, ProgressBar




def _installPrompts() -> None:
    """Give venom-console's Command the extra prompts in place, so `venom.Command` stays the very same
    class every package already subclasses (a subclass here would split the hierarchy in two)."""
    for name, member in vars(InteractsWithIO).items():
        if not name.startswith("__"):
            setattr(ConsoleCommand, name, member)


_installPrompts()
Command = ConsoleCommand

__all__ = ["Application", "Command", "ConsoleCommand", "ProgressBar", "Signature"]

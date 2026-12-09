"""Venom's console layer.

The command framework itself lives in the venom-console package
(https://github.com/Laozofficial/venom-console), Venom's illuminate/console.
This module re-exports it so application code writes `from venom import Command`
and never has to know which repository a class comes from.

The framework contributes its own commands (serve, migrate, make:*) through the
`venom.commands` entry point group declared in pyproject.toml.
"""

from venom_console import Application, Command, Signature

__all__ = ["Application", "Command", "Signature"]

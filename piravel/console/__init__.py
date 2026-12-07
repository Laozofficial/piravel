"""Piravel's console layer.

The command framework itself lives in the piravel-console package
(https://github.com/Laozofficial/piravel-console), Piravel's illuminate/console.
This module re-exports it so application code writes `from piravel import Command`
and never has to know which repository a class comes from.

The framework contributes its own commands (serve, migrate, make:*) through the
`piravel.commands` entry point group declared in pyproject.toml.
"""

from piravel_console import Application, Command, Signature

__all__ = ["Application", "Command", "Signature"]

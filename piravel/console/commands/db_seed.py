"""db:seed runs database/seeders/DatabaseSeeder.py, or the class named with --class."""

from __future__ import annotations

import importlib

from piravel.console import Command
from piravel.database.seeder import Seeder
from piravel.support.project import bootApplication


def runSeeder(command: Command, className: str | None = None) -> None:
    bootApplication()
    className = className or "DatabaseSeeder"
    moduleName = className if "." in className else f"database.seeders.{className}"
    shortName = className.rsplit(".", 1)[-1]
    try:
        module = importlib.import_module(moduleName)
    except ModuleNotFoundError as missing:
        command.fail(f"No seeder named {shortName} was found. Expected database/seeders/{shortName}.py "
                     f"to define class {shortName}(Seeder). Create one with: piravel make:seeder {shortName}")
        raise missing
    seederClass = getattr(module, shortName, None)
    if seederClass is None or not (isinstance(seederClass, type) and issubclass(seederClass, Seeder)):
        command.fail(f"database/seeders/{shortName}.py does not define class {shortName}(Seeder).")
    seeder = seederClass()
    seeder.command = command
    command.comment(f"Seeding: {shortName}")
    seeder.run()
    command.info(f"Seeded:  {shortName}")
    command.newLine()
    command.info("Database seeding completed successfully.")


class DbSeedCommand(Command):
    signature = "db:seed {--class=DatabaseSeeder : The seeder class to run} {--database= : The database connection to use}"
    description = "Seed the database with records"

    def handle(this) -> int:
        runSeeder(this, this.option("class"))
        return 0

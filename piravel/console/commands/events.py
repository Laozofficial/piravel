"""Event console commands: make:event, make:listener, event:list."""

from __future__ import annotations

from piravel.console import Command
from piravel.console.commands.make.generator import GeneratorCommand
from piravel.support.project import bootApplication


class MakeEventCommand(GeneratorCommand):
    signature = "make:event {name : The name of the event} {--force : Overwrite if it exists}"
    description = "Create a new event class"
    type = "Event"
    folder = ("app", "Events")

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "event.stub", {}) else 1


class MakeListenerCommand(GeneratorCommand):
    signature = (
        "make:listener {name : The name of the listener}"
        " {--e|event= : The event class the listener handles}"
        " {--queued : Make the listener run on the queue}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new event listener class"
    type = "Listener"
    folder = ("app", "Listeners")

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        eventName = (this.option("event") or "").strip()
        if eventName:
            eventClass = eventName.rsplit(".", 1)[-1].rsplit("/", 1)[-1]
            eventImport = f"from app.Events import {eventClass}\n"
            eventHint = f": {eventClass}"
        else:
            eventImport, eventHint = "", ""
        stub = "listener.queued.stub" if this.option("queued") else "listener.stub"
        path = this.writeClass(className, stub, {"eventImport": eventImport, "eventHint": eventHint})
        if path and not eventName:
            this.comment("Type hint the event on handle() and the listener is discovered automatically.")
        return 0 if path else 1


class EventListCommand(Command):
    signature = "event:list {--event= : Filter the events by name}"
    description = "List the application's events and listeners"

    def handle(this) -> int:
        from piravel.events import Event

        bootApplication()
        wanted = (this.option("event") or "").lower()
        rows = []
        registered = {**Event.dispatcher.listeners, **Event.dispatcher.wildcards}
        for name in sorted(registered):
            if wanted and wanted not in name.lower():
                continue
            for listener in registered[name]:
                rows.append([name, _describe(listener)])
        if not rows:
            this.comment("Your application doesn't have any events matching the given criteria.")
            return 0
        this.table(["Event", "Listener"], rows)
        return 0


def _describe(listener: object) -> str:
    if isinstance(listener, type):
        from piravel.contracts import ShouldQueue

        suffix = " (queued)" if issubclass(listener, ShouldQueue) else ""
        return f"{listener.__module__}.{listener.__name__}{suffix}"
    if isinstance(listener, str):
        return listener
    name = getattr(listener, "__qualname__", repr(listener))
    module = getattr(listener, "__module__", "")
    return f"{module}.{name}" if module else name

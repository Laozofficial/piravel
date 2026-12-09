"""Notification console commands: make:notification, notifications:table."""

from __future__ import annotations

from piravel.console.commands.auth import ProjectCommand
from piravel.console.commands.make.generator import GeneratorCommand
from piravel.console.commands.orm import RequiresSnakeorm


class MakeNotificationCommand(GeneratorCommand):
    signature = (
        "make:notification {name : The name of the notification}"
        " {--m|markdown= : Create a new Markdown template for the notification}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new notification class"
    type = "Notification"
    folder = ("app", "Notifications")

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        markdown = (this.option("markdown") or "").strip()
        if not markdown:
            return 0 if this.writeClass(className, "notification.stub", {}) else 1
        subject = " ".join(_words(className.rsplit(".", 1)[-1]))
        if not this.writeClass(className, "notification.markdown.stub", {"view": markdown, "subject": subject}):
            return 1
        this._writeMarkdownView(markdown)
        return 0

    def _writeMarkdownView(this, view: str) -> None:
        from piravel.support.project import basePath

        target = basePath() / "resources" / "views" / (view.replace(".", "/") + ".blade.html")
        if target.exists():
            this.comment(f"View {target.relative_to(basePath())} already exists.")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(this.render("mail.markdown.blade.stub", {}), encoding="utf-8", newline="\n")
        this.info(f"Created {target.relative_to(basePath()).as_posix()}")


def _words(name: str) -> list[str]:
    import re

    return re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", name)


class NotificationsTableCommand(RequiresSnakeorm, ProjectCommand):
    signature = "notifications:table"
    description = "Create a migration for the notifications table"

    def handle(this) -> int:
        this.writeMigration("create_notifications_table", "create_notifications_table.stub")
        return 0

"""Mail console commands: make:mail and mail:publish."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from piravel.console.commands.auth import ProjectCommand
from piravel.console.commands.make.generator import GeneratorCommand, snake
from piravel.mail.markdown import RESOURCES


class MakeMailCommand(GeneratorCommand):
    signature = (
        "make:mail {name : The name of the mailable}"
        " {--m|markdown= : Create a new Markdown template for the mailable}"
        " {--view= : Create a new Blade template for the mailable}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new email class"
    type = "Mailable"
    folder = ("app", "Mail")

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        markdown = this.option("markdown")
        view = this.option("view")
        if markdown == "" or markdown is True:
            markdown = "mail." + snake(className).replace("_", "-")
        if view == "" or view is True:
            view = "mail." + snake(className).replace("_", "-")
        if markdown:
            stub, replacements = "mail.markdown.stub", {"view": markdown}
        elif view:
            stub, replacements = "mail.view.stub", {"view": view}
        else:
            stub, replacements = "mail.stub", {}
        replacements["subject"] = re.sub(r"(?<!^)(?=[A-Z])", " ", className)
        path = this.writeClass(className, stub, replacements)
        if not path:
            return 1
        template = markdown or view
        if template:
            this._writeTemplate(template, "markdown" if markdown else "view")
        return 0

    def _writeTemplate(this, name: str, kind: str) -> None:
        relativePath = Path("resources", "views", *name.split(".")).with_suffix(".blade.html")
        target = this.root() / relativePath
        if target.exists() and not this.option("force"):
            this.comment(f"View already exists: {relativePath.as_posix()}")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(this.render(f"mail.{kind}.blade.stub", {}), encoding="utf-8", newline="\n")
        this.info(f"View [{relativePath.as_posix()}] created successfully.")


class MailPublishCommand(ProjectCommand):
    signature = "mail:publish {--force : Overwrite the published files}"
    description = "Copy the Markdown mail components and theme into resources/views/vendor/mail"

    def handle(this) -> int:
        destination = this.root() / "resources" / "views" / "vendor" / "mail"
        copied = 0
        for source in sorted(RESOURCES.rglob("*")):
            if source.is_dir():
                continue
            target = destination / source.relative_to(RESOURCES)
            if target.exists() and not this.option("force"):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            copied += 1
        this.info(f"Published {copied} file(s) to resources/views/vendor/mail.")
        this.comment("Point config/mail.py at them: 'markdown': {'theme': 'default', 'paths': ['resources/views/vendor/mail']}")
        return 0

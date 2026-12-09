"""Generators that are one stub and one folder."""

from piravel.console.commands.make.generator import GeneratorCommand, snake
from piravel.console.commands.orm import RequiresSnakeorm


class MakeRequestCommand(GeneratorCommand):
    signature = "make:request {name : The name of the form request} {--force : Overwrite if it exists}"
    description = "Create a new form request class"
    type = "Request"
    folder = ("app", "Http", "Requests")
    suffix = "Request"

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "request.stub", {}) else 1


class MakeResourceCommand(GeneratorCommand):
    signature = (
        "make:resource {name : The name of the API resource}"
        " {--c|collection : Create a resource collection}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new API resource"
    type = "Resource"
    folder = ("app", "Http", "Resources")
    suffix = "Resource"

    def handle(this) -> int:
        name = this.argument("name")
        if this.option("collection") or name.endswith("Collection"):
            className = name if name.endswith("Collection") else name + "Collection"
            resource = className[: -len("Collection")] + "Resource"
            return 0 if this.writeClass(className, "resource.collection.stub", {"resource": resource}) else 1
        return 0 if this.writeClass(this.qualifyClass(name), "resource.stub", {}) else 1


class MakePolicyCommand(GeneratorCommand):
    signature = (
        "make:policy {name : The name of the policy}"
        " {--m|model= : The model the policy applies to}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new policy class"
    type = "Policy"
    folder = ("app", "Policies")
    suffix = "Policy"

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        model = this.option("model") or className[: -len("Policy")]
        variable = snake(model)
        replacements = {
            "modelImport": f", {model}" if model != "User" else "",
            "modelVariable": variable or "model",
            "modelHint": f": {model}",
        }
        return 0 if this.writeClass(className, "policy.stub", replacements) else 1


class MakeMiddlewareCommand(GeneratorCommand):
    signature = "make:middleware {name : The name of the middleware} {--force : Overwrite if it exists}"
    description = "Create a new middleware class"
    type = "Middleware"
    folder = ("app", "Http", "Middleware")

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "middleware.stub", {}) else 1


class MakeCommandCommand(GeneratorCommand):
    signature = (
        "make:command {name : The name of the command class}"
        " {--command= : The terminal command that will be used to invoke the class}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new console command"
    type = "Console command"
    folder = ("app", "Console", "Commands")
    suffix = "Command"

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        command = this.option("command") or "app:" + snake(className[: -len("Command")]).replace("_", "-")
        path = this.writeClass(className, "command.stub", {"command": command})
        if path:
            this.comment(f"Run it with: piravel {command}  (commands in app/Console/Commands are found on their own)")
        return 0 if path else 1


class MakeViewCommand(GeneratorCommand):
    signature = "make:view {name : The dotted view name, like posts.index} {--force : Overwrite if it exists}"
    description = "Create a new view"
    type = "View"

    def handle(this) -> int:
        name = this.argument("name").strip()
        relativePath = name.replace(".", "/") + ".blade.html"
        path = this.root() / "resources" / "views" / relativePath
        if path.exists() and not this.option("force"):
            this.error(f"View already exists: resources/views/{relativePath}")
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        title = name.split(".")[-1].replace("_", " ").title()
        path.write_text(this.render("view.stub", {"title": title}), encoding="utf-8", newline="\n")
        this.info(f"View [resources/views/{relativePath}] created successfully.")
        return 0


class MakeSeederCommand(RequiresSnakeorm, GeneratorCommand):
    signature = "make:seeder {name : The name of the seeder} {--force : Overwrite if it exists}"
    description = "Create a new seeder class"
    type = "Seeder"
    folder = ("database", "seeders")
    suffix = "Seeder"

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "seeder.stub", {}) else 1


class MakeComponentCommand(GeneratorCommand):
    signature = (
        "make:component {name : The component name, like alert or forms.input}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new Blade component view"
    type = "Component"

    def handle(this) -> int:
        name = this.argument("name").strip().replace("/", ".").removeprefix("components.")
        relativePath = name.replace(".", "/") + ".blade.html"
        path = this.root() / "resources" / "views" / "components" / relativePath
        if path.exists() and not this.option("force"):
            this.error(f"Component already exists: resources/views/components/{relativePath}")
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        className = name.replace(".", "-")
        path.write_text(this.render("component.stub", {"path": name.replace(".", "/"), "tag": name, "className": className}),
                        encoding="utf-8", newline="\n")
        this.info(f"Component [resources/views/components/{relativePath}] created successfully.")
        this.comment(f"Use it as <x-{name}>...</x-{name}>")
        return 0


class MakeFactoryCommand(RequiresSnakeorm, GeneratorCommand):
    signature = (
        "make:factory {name : The name of the factory}"
        " {--m|model= : The model the factory builds}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new model factory"
    type = "Factory"
    folder = ("database", "factories")
    suffix = "Factory"

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        model = this.option("model") or className[: -len("Factory")]
        return 0 if this.writeClass(className, "factory.stub", {"model": model}) else 1

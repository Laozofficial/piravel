from piravel.console.commands.make.generator import GeneratorCommand, plural, snake


class MakeControllerCommand(GeneratorCommand):
    signature = (
        "make:controller {name : The name of the controller}"
        " {--api : Exclude the create and edit methods}"
        " {--r|resource : Generate a resource controller}"
        " {--m|model= : Generate a resource controller for the given model}"
        " {--i|invokable : Generate a single-method controller}"
        " {--force : Overwrite the controller if it exists}"
    )
    description = "Create a new controller class"
    type = "Controller"
    folder = ("app", "Http", "Controllers")
    suffix = "Controller"

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        model = this.option("model")
        base = className[: -len("Controller")]
        param = snake(model) if model else snake(base)
        viewPrefix = plural(snake(model)) if model else plural(snake(base))
        if this.option("invokable"):
            stub = "controller.invokable.stub"
        elif this.option("api"):
            stub = "controller.api.stub"
        elif this.option("resource") or model:
            stub = "controller.resource.stub"
        else:
            stub = "controller.plain.stub"
        return 0 if this.writeClass(className, stub, {"param": param, "viewPrefix": viewPrefix, "viewName": snake(base)}) else 1

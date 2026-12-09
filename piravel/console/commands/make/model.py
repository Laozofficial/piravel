from piravel.console.commands.make.generator import GeneratorCommand, plural, snake
from piravel.console.commands.orm import RequiresSnakeorm


class MakeModelCommand(RequiresSnakeorm, GeneratorCommand):
    signature = (
        "make:model {name : The name of the model}"
        " {--m|migration : Create a new migration file for the model}"
        " {--f|factory : Create a new factory for the model}"
        " {--s|seed : Create a new seeder for the model}"
        " {--c|controller : Create a new controller for the model}"
        " {--r|resource : Make the controller a resource controller}"
        " {--api : Make the controller an API controller}"
        " {--R|requests : Create new form request classes for the controller}"
        " {--p|policy : Create a new policy for the model}"
        " {--a|all : Generate a migration, factory, seeder, policy, resource controller and form requests}"
        " {--force : Overwrite the model if it exists}"
    )
    description = "Create a new model class"
    type = "Model"
    folder = ("app", "Models")

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        table = plural(snake(className))
        if not this.writeClass(className, "model.stub", {"table": table}):
            return 1
        everything = this.option("all")
        if everything or this.option("migration"):
            this.call("make:migration", [f"create_{table}_table", "--create", table])
        if everything or this.option("factory"):
            this.call("make:factory", [f"{className}Factory", "--model", className])
        if everything or this.option("seed"):
            this.call("make:seeder", [f"{className}Seeder"])
        if everything or this.option("policy"):
            this.call("make:policy", [f"{className}Policy", "--model", className])
        if everything or this.option("controller") or this.option("resource") or this.option("api"):
            args = [f"{className}Controller", "--model", className]
            if this.option("api"):
                args.append("--api")
            this.call("make:controller", args)
        if everything or this.option("requests"):
            this.call("make:request", [f"Store{className}Request"])
            this.call("make:request", [f"Update{className}Request"])
        return 0

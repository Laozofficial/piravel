"""More generators: make:observer, make:rule, make:provider, make:channel, make:exception, make:enum,
make:interface, make:class, make:trait and make:scope."""

from __future__ import annotations

import re

from venom.console.commands.make.generator import GeneratorCommand, snake


class MakeObserverCommand(GeneratorCommand):
    signature = (
        "make:observer {name : The name of the observer}"
        " {--m|model= : The model the observer watches}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new model observer class"
    type = "Observer"
    folder = ("app", "Observers")

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        model = (this.option("model") or "").strip().replace("/", ".").rsplit(".", 1)[-1]
        if not model:
            return 0 if this.writeClass(className, "observer.plain.stub", {}) else 1
        replacements = {
            "model": model,
            "modelImport": f"from app.Models import {model}\n",
            "modelVariable": snake(model) or "model",
            "modelHint": f": {model}",
        }
        path = this.writeClass(className, "observer.stub", replacements)
        if path:
            this.comment(f"Register it in a service provider's boot(): {model}.observe({className})")
        return 0 if path else 1


class MakeRuleCommand(GeneratorCommand):
    signature = (
        "make:rule {name : The name of the rule}"
        " {--i|implicit : Run the rule even when the attribute is empty}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new validation rule"
    type = "Rule"
    folder = ("app", "Rules")

    def handle(this) -> int:
        implicit = "    implicit = True\n\n" if this.option("implicit") else ""
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "rule.stub", {"implicit": implicit}) else 1


class MakeProviderCommand(GeneratorCommand):
    signature = "make:provider {name : The name of the provider} {--force : Overwrite if it exists}"
    description = "Create a new service provider class"
    type = "Provider"
    folder = ("app", "Providers")
    exportClass = False

    def handle(this) -> int:
        className = this.qualifyClass(this.argument("name"))
        path = this.writeClass(className, "provider.stub", {})
        if path is None:
            return 1
        dotted = ".".join(("app", "Providers", *getattr(this, "subfolders", ()), className))
        if this.registerProvider(dotted):
            this.info(f"Provider [{dotted}] added to bootstrap/providers.py.")
        return 0

    def registerProvider(this, dotted: str) -> bool:
        """Add the provider to bootstrap/providers.py, so it loads without another step."""
        listing = this.root() / "bootstrap" / "providers.py"
        source = listing.read_text(encoding="utf-8") if listing.exists() else ""
        if f"'{dotted}'" in source or f'"{dotted}"' in source:
            return False
        found = re.search(r"providers\s*=\s*\[(.*?)\]", source, re.DOTALL)
        if found is None:
            listing.parent.mkdir(parents=True, exist_ok=True)
            listing.write_text(source.rstrip("\n") + ("\n\n" if source.strip() else "") + f"providers = ['{dotted}']\n", encoding="utf-8")
            return True
        inside = found.group(1).rstrip()
        separator = "" if not inside.strip() else (" " if inside.endswith(",") else ", ")
        if "\n" in inside:
            replacement = f"providers = [{inside}{',' if inside.strip() and not inside.endswith(',') else ''}\n    '{dotted}',\n]"
        else:
            replacement = f"providers = [{inside}{separator}'{dotted}']"
        listing.write_text(source[:found.start()] + replacement + source[found.end():], encoding="utf-8")
        return True


class MakeChannelCommand(GeneratorCommand):
    signature = "make:channel {name : The name of the channel} {--force : Overwrite if it exists}"
    description = "Create a new broadcast channel class"
    type = "Channel"
    folder = ("app", "Broadcasting")

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "channel.stub", {}) else 1


class MakeExceptionCommand(GeneratorCommand):
    signature = (
        "make:exception {name : The name of the exception}"
        " {--render : Add a render method, to turn the exception into a response}"
        " {--report : Add a report method, to decide how the exception is logged}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new custom exception class"
    type = "Exception"
    folder = ("app", "Exceptions")

    def handle(this) -> int:
        methods = []
        if this.option("report"):
            methods.append('\n    def report(this):\n        """Report the exception. Return False to let the default logging run too."""\n        pass\n')
        if this.option("render"):
            methods.append('\n    def render(this, request):\n        """Render the exception into an HTTP response."""\n        pass\n')
        replacements = {"methods": "".join(methods) if methods else "\n    pass\n"}
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "exception.stub", replacements) else 1


class MakeEnumCommand(GeneratorCommand):
    signature = (
        "make:enum {name : The name of the enum}"
        " {--s|string : A string backed enum}"
        " {--i|int : An integer backed enum}"
        " {--force : Overwrite if it exists}"
    )
    description = "Create a new enum"
    type = "Enum"
    folder = ("app", "Enums")

    def handle(this) -> int:
        base = "str, Enum" if this.option("string") else ("int, Enum" if this.option("int") else "Enum")
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "enum.stub", {"base": base}) else 1


class MakeInterfaceCommand(GeneratorCommand):
    signature = "make:interface {name : The name of the interface} {--force : Overwrite if it exists}"
    description = "Create a new interface (a typing Protocol)"
    type = "Interface"
    folder = ("app", "Contracts")

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "interface.stub", {}) else 1


class MakeClassCommand(GeneratorCommand):
    signature = "make:class {name : The name of the class} {--force : Overwrite if it exists}"
    description = "Create a new class"
    type = "Class"
    folder = ("app",)
    exportClass = False

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "class.stub", {}) else 1


class MakeTraitCommand(GeneratorCommand):
    signature = "make:trait {name : The name of the trait} {--force : Overwrite if it exists}"
    description = "Create a new trait (a mixin class)"
    type = "Trait"
    folder = ("app", "Concerns")

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "trait.stub", {}) else 1


class MakeScopeCommand(GeneratorCommand):
    signature = "make:scope {name : The name of the scope} {--force : Overwrite if it exists}"
    description = "Create a new query scope class"
    type = "Scope"
    folder = ("app", "Models", "Scopes")

    def handle(this) -> int:
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), "scope.stub", {}) else 1


class MakeCastCommand(GeneratorCommand):
    signature = ("make:cast {name : The name of the cast} {--inbound : A cast that only changes values on the way in} "
                 "{--force : Overwrite if it exists}")
    description = "Create a new custom VenomORM cast class"
    type = "Cast"
    folder = ("app", "Casts")

    def handle(this) -> int:
        stub = "cast.inbound.stub" if this.option("inbound") else "cast.stub"
        return 0 if this.writeClass(this.qualifyClass(this.argument("name")), stub, {}) else 1


__all__ = ["MakeCastCommand", "MakeChannelCommand", "MakeClassCommand", "MakeEnumCommand", "MakeExceptionCommand", "MakeInterfaceCommand",
           "MakeObserverCommand", "MakeProviderCommand", "MakeRuleCommand", "MakeScopeCommand", "MakeTraitCommand"]

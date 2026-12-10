"""The extra make: generators, make:job --batched, stub:publish overrides, vendor:publish with
publishes(), Artisan.call / output / queue, and the prompt helpers."""

import io
import sys

from venom_console import Application as ConsoleApplication
from venom_console.output import Output


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def read(project, relativePath):
    return (project / relativePath).read_text(encoding="utf-8")


def console():
    from venom.console.commands.queue import MakeJobCommand
    from venom.console.commands.registry import frameworkCommandClasses

    stream = io.StringIO()
    app = ConsoleApplication("Test", "0", Output(stream, stream, color=False))
    app._discovered = True
    app.add(MakeJobCommand, *frameworkCommandClasses())
    return app, stream


def run(app, stream, *argv):
    stream.seek(0)
    stream.truncate()
    code = app.run(list(argv))
    return code, stream.getvalue()


def test_make_generators_write_importable_classes(project):
    app, stream = console()
    write(project, "app/Models/__init__.py", "class User:\n    pass\n")
    cases = [
        (["make:observer", "UserObserver", "--model=User"], "app/Observers/UserObserver.py", "def created(this, user: User):"),
        (["make:observer", "AuditObserver"], "app/Observers/AuditObserver.py", "class AuditObserver:"),
        (["make:rule", "Uppercase"], "app/Rules/Uppercase.py", "class Uppercase(ValidationRule):"),
        (["make:rule", "Required2", "--implicit"], "app/Rules/Required2.py", "implicit = True"),
        (["make:provider", "BillingServiceProvider"], "app/Providers/BillingServiceProvider.py", "class BillingServiceProvider(ServiceProvider):"),
        (["make:channel", "OrderChannel"], "app/Broadcasting/OrderChannel.py", "def join(this, user, *parameters):"),
        (["make:exception", "PaymentFailed", "--render", "--report"], "app/Exceptions/PaymentFailed.py", "def render(this, request):"),
        (["make:enum", "Status", "--string"], "app/Enums/Status.py", "class Status(str, Enum):"),
        (["make:interface", "PaymentGateway"], "app/Contracts/PaymentGateway.py", "class PaymentGateway(Protocol):"),
        (["make:class", "Services/Invoicer"], "app/Services/Invoicer.py", "class Invoicer:"),
        (["make:trait", "HasSlug"], "app/Concerns/HasSlug.py", "class HasSlug:"),
        (["make:scope", "PublishedScope"], "app/Models/Scopes/PublishedScope.py", "def __call__(this, query, *arguments):"),
        (["make:cast", "AsAddress"], "app/Casts/AsAddress.py", "class AsAddress(CastsAttributes):"),
        (["make:cast", "Lowercase", "--inbound"], "app/Casts/Lowercase.py", "class Lowercase(CastsInboundAttributes):"),
        (["make:job", "ImportRows", "--batched"], "app/Jobs/ImportRows.py", "class ImportRows(Job, Batchable):"),
    ]
    for argv, relativePath, expected in cases:
        code, out = run(app, stream, *argv)
        assert code == 0, out
        assert expected in read(project, relativePath), relativePath
        assert "—" not in read(project, relativePath)
    assert "def report(this):" in read(project, "app/Exceptions/PaymentFailed.py")
    assert read(project, "bootstrap/providers.py").strip() == "providers = ['app.Providers.BillingServiceProvider']"
    write(project, "bootstrap/providers.py", "providers = ['app.Providers.AppServiceProvider']\n")
    assert run(app, stream, "make:provider", "ShopServiceProvider")[0] == 0
    assert "'app.Providers.AppServiceProvider', 'app.Providers.ShopServiceProvider'" in read(project, "bootstrap/providers.py")
    assert run(app, stream, "make:rule", "Uppercase")[0] == 1

    sys.path.insert(0, str(project))
    try:
        for name in [name for name in sys.modules if name == "app" or name.startswith("app.")]:
            del sys.modules[name]
        from app.Enums.Status import Status
        from app.Exceptions.PaymentFailed import PaymentFailed
        from app.Models.Scopes.PublishedScope import PublishedScope
        from app.Rules.Uppercase import Uppercase

        assert issubclass(PaymentFailed, Exception) and Status.__name__ == "Status"
        assert PublishedScope()("query") == "query"
        assert Uppercase().validate("name", "x", lambda message: None) is None
    finally:
        sys.path.remove(str(project))


def test_stub_publish_lets_the_project_customise_generators(project):
    app, stream = console()
    code, out = run(app, stream, "stub:publish")
    assert code == 0 and (project / "stubs" / "class.stub").exists()
    write(project, "stubs/class.stub", "# house style\nclass {{ class }}:\n    pass\n")
    assert run(app, stream, "stub:publish")[0] == 0
    assert read(project, "stubs/class.stub").startswith("# house style")
    assert run(app, stream, "make:class", "Helper")[0] == 0
    assert read(project, "app/Helper.py").startswith("# house style\nclass Helper:")


def test_vendor_publish_copies_what_providers_offer(project):
    write(project, "packages/courier/__init__.py", "")
    write(project, "packages/courier/config/courier.py", "config = {'driver': 'gig'}\n")
    write(project, "packages/courier/views/label.fang.html", "<p>label</p>")
    write(project, "packages/courier/provider.py", """
from venom import ServiceProvider

class CourierServiceProvider(ServiceProvider):
    def boot(this):
        this.publishes({'config/courier.py': 'config/courier.py'}, 'courier-config')
        this.publishes({'views': 'resources/views/vendor/courier'}, ['courier-views'])
""")
    write(project, "bootstrap/providers.py", "dontDiscover = ['*']\nproviders = ['packages.courier.provider.CourierServiceProvider']\n")
    app, stream = console()
    code, out = run(app, stream, "vendor:publish")
    assert code == 0 and "Provider: packages.courier.provider.CourierServiceProvider" in out and "Tag: courier-config" in out
    code, out = run(app, stream, "vendor:publish", "--tag=courier-config")
    assert code == 0 and "Copied config/courier.py" in out
    assert read(project, "config/courier.py") == "config = {'driver': 'gig'}\n"
    assert not (project / "resources/views/vendor/courier").exists()
    write(project, "config/courier.py", "config = {'driver': 'mine'}\n")
    code, out = run(app, stream, "vendor:publish", "--provider=packages.courier.provider.CourierServiceProvider")
    assert "Skipped config/courier.py" in out and read(project, "config/courier.py") == "config = {'driver': 'mine'}\n"
    assert read(project, "resources/views/vendor/courier/label.fang.html") == "<p>label</p>"
    code, out = run(app, stream, "vendor:publish", "--all", "--force")
    assert code == 0 and read(project, "config/courier.py") == "config = {'driver': 'gig'}\n"


def test_artisan_call_output_and_queue(project):
    write(project, "routes/console.py", """
from venom import Artisan

@Artisan.command('greet {name} {--shout}')
def greet(command):
    text = f"Hello {command.argument('name')}"
    command.line(text.upper() if command.option('shout') else text)
    return 3
""")
    write(project, "config/queue.py", "config = {'default': 'sync', 'connections': {'sync': {'driver': 'sync'}}, 'failed': {'driver': 'array'}}\n")
    from venom import Artisan, Bus
    from venom.console.artisan import QueuedCommand
    from venom.console.project import registerProjectCommands
    from venom.support.project import bootApplication

    bootApplication()
    app, _stream = console()
    registerProjectCommands(app)
    Artisan.useApplication(app)
    try:
        assert Artisan.call("greet", {"name": "Ada", "--shout": True}) == 3
        assert Artisan.output() == "HELLO ADA\n"
        assert Artisan.call("greet Grace") == 3 and Artisan.output() == "Hello Grace\n"
        assert Artisan.call("greet", ["Linus"]) == 3 and "Linus" in Artisan.output()
        assert Artisan.has("greet") and "make:observer" in Artisan.all()
        fake = Bus.fake()
        Artisan.queue("greet", {"name": "Queued"}).onQueue("commands")
        fake.assertDispatched(QueuedCommand, lambda job: job.command == "greet" and job.queue == "commands")
        Bus.restore()
        Artisan.queue("greet", {"name": "Now"})
        assert Artisan.output() == "Hello Now\n"
    finally:
        Artisan.useApplication(None)


def test_prompt_helpers_and_progress_bar(monkeypatch):
    from venom.console import Command

    class Survey(Command):
        signature = "survey"

        def handle(this):
            this.line("name=" + this.anticipate("Name?", ["Taylor", "Dayle"]))
            this.line("roles=" + ",".join(this.choice("Roles?", ["admin", "editor", "viewer"], default="viewer", multiple=True)))
            this.line("one=" + this.choice("One?", ["red", "blue"], default="blue"))
            this.line("ok=" + str(this.confirm("Sure?", True)))
            total = this.withProgressBar([1, 2, 3], lambda item: item * 2)
            this.line("total=" + str(sum(total)))
            return 0

    answers = iter(["Tay", "0, 2", "", "", ""])
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(f"{answer}\n" for answer in answers)))
    stream = io.StringIO()
    code = Survey(None, Output(stream, stream, color=False)).run([])
    out = stream.getvalue()
    assert code == 0
    assert "name=Taylor" in out and "roles=admin,viewer" in out and "one=blue" in out and "ok=True" in out
    assert " 3/3 [============================] 100%" in out and "total=12" in out

from piravel import Command, Context, context, ctx, public, throw
from piravel.console.commands.about import AboutCommand


def test_context_is_available_outside_a_request():
    c = context()
    assert isinstance(c, Context)
    assert c.request is None


def test_context_bag_round_trips():
    with Context(request="fake") as c:
        c.set("tenant", 7)
        assert context() is c
        assert context().get("tenant") == 7
        assert context().has("tenant")
    assert context().request is None


def test_ctx_namespace_exposes_every_injectable():
    for name in ctx.__all__:
        assert hasattr(ctx, name), name


def test_public_marks_visibility():
    @public
    def action(this):
        return 1

    assert action.__visibility__ == "public"


def test_throw_raises():
    try:
        throw(ValueError("boom"))
    except ValueError as e:
        assert str(e) == "boom"
    else:
        raise AssertionError("throw() did not raise")


def test_command_is_the_console_packages_command():
    import piravel_console

    assert Command is piravel_console.Command


def test_about_command_runs(capsys):
    import io

    from piravel_console.output import Output

    out = io.StringIO()
    assert AboutCommand(None, Output(out, color=False)).run([]) == 0
    assert "piravel-console" in out.getvalue()

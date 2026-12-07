from piravel import Context, context, ctx, public, throw
from piravel.console.application import main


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


def test_console_version(capsys):
    assert main(["--version"]) == 0
    assert "Piravel 0.0.1" in capsys.readouterr().out

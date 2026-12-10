"""venom serve: the development server, and the flag it sets for packages while it reloads."""

import os

import uvicorn


def run(console, *argv):
    from venom.console.commands.serve import ServeCommand

    app, stdout, stderr = console
    app.add(ServeCommand)
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def test_serve_marks_the_reloading_development_server(project, console, monkeypatch):
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **options: calls.append(options))
    monkeypatch.delenv("VENOM_DEV_SERVER", raising=False)
    code, out, _ = run(console, "serve", "--port=8999")
    assert code == 0
    assert calls[0]["reload"] is True and calls[0]["port"] == 8999
    assert os.environ["VENOM_DEV_SERVER"] == "1"


def test_serve_without_reload_sets_no_flag(project, console, monkeypatch):
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **options: calls.append(options))
    monkeypatch.delenv("VENOM_DEV_SERVER", raising=False)
    code, _, _ = run(console, "serve", "--no-reload")
    assert code == 0
    assert calls[0]["reload"] is False
    assert "VENOM_DEV_SERVER" not in os.environ

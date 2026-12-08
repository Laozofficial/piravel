import io
from pathlib import Path

import pytest

from piravel_console import Application as ConsoleApplication
from piravel_console.output import Output

SKELETON = {
    "app/__init__.py": "",
    "app/controllers/__init__.py": "",
    "app/models/__init__.py": "",
    "routes/__init__.py": "",
    "routes/web.py": "",
    "routes/api.py": "",
    ".env": "APP_NAME=Testbed\nAPP_DEBUG=true\n",
    "resources/views/welcome.blade.html": "<h1>{{ $appName }}</h1><p>{{ $message }}</p>",
}


@pytest.fixture
def project(tmp_path: Path, monkeypatch):
    """A throwaway Piravel project. Returns its root; commands and the kernel find it through the env."""
    for relativePath, content in SKELETON.items():
        file = tmp_path / relativePath
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
    monkeypatch.setenv("PIRAVEL_BASE_PATH", str(tmp_path))
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_DEBUG", raising=False)
    return tmp_path


@pytest.fixture
def console():
    """A console application wired to the framework's commands, with captured output."""
    from piravel.console.commands.make.controller import MakeControllerCommand
    from piravel.console.commands.make.migration import MakeMigrationCommand
    from piravel.console.commands.make.model import MakeModelCommand
    from piravel.console.commands.make.simple import (
        MakeCommandCommand,
        MakeMiddlewareCommand,
        MakePolicyCommand,
        MakeRequestCommand,
        MakeResourceCommand,
        MakeViewCommand,
    )
    from piravel.console.commands.route_list import RouteListCommand

    stdout, stderr = io.StringIO(), io.StringIO()
    app = ConsoleApplication("Test", "0", Output(stdout, stderr, color=False))
    app._discovered = True
    app.add(MakeControllerCommand, MakeMigrationCommand, MakeModelCommand, MakeRequestCommand,
            MakeResourceCommand, MakePolicyCommand, MakeMiddlewareCommand, MakeCommandCommand,
            MakeViewCommand, RouteListCommand)
    return app, stdout, stderr

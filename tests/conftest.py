import io
from pathlib import Path

import pytest

from piravel_console import Application as ConsoleApplication
from piravel_console.output import Output

BASE_CONTROLLER = "from piravel import Controller as BaseController\n\n\nclass Controller(BaseController):\n    pass\n"
APP_CONFIG = (
    "from piravel import env\n\n"
    "config = {'name': env('APP_NAME', 'Piravel'), 'env': env('APP_ENV', 'production'), 'key': env('APP_KEY'), "
    "'url': env('APP_URL', 'http://localhost'), 'debug': env('APP_DEBUG', False), 'greeting': 'hello'}\n"
)

SKELETON = {
    "app/__init__.py": "",
    "app/Http/__init__.py": "",
    "app/Http/Controllers/__init__.py": "",
    "app/Http/Controllers/Controller.py": BASE_CONTROLLER,
    "app/Models/__init__.py": "",
    "app/Providers/__init__.py": "",
    "bootstrap/__init__.py": "",
    "config/__init__.py": "",
    "config/app.py": APP_CONFIG,
    "public/robots.txt": "User-agent: *\n",
    "routes/__init__.py": "",
    "routes/web.py": "",
    "routes/api.py": "",
    ".env": "APP_NAME=Testbed\nAPP_ENV=testing\nAPP_DEBUG=true\nAPP_KEY=base64:dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleTEyMzQ=\n",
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
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("APP_KEY", raising=False)
    return tmp_path


@pytest.fixture
def console():
    """A console application wired to the framework's commands, with captured output."""
    from piravel.console.commands.make.controller import MakeControllerCommand
    from piravel.console.commands.make.migration import MakeMigrationCommand
    from piravel.console.commands.make.model import MakeModelCommand
    from piravel.console.commands.make.simple import (
        MakeCommandCommand,
        MakeComponentCommand,
        MakeMiddlewareCommand,
        MakePolicyCommand,
        MakeRequestCommand,
        MakeResourceCommand,
        MakeSeederCommand,
        MakeViewCommand,
    )
    from piravel.console.commands.db_seed import DbSeedCommand
    from piravel.console.commands.migrate import (
        MigrateCommand,
        MigrateFreshCommand,
        MigrateRefreshCommand,
        MigrateResetCommand,
        MigrateRollbackCommand,
        MigrateStatusCommand,
    )
    from piravel.console.commands.route_list import RouteListCommand
    from piravel.console.commands.view import ViewCacheCommand, ViewClearCommand
    from piravel.console.commands.mail import MailPublishCommand, MakeMailCommand
    from piravel.console.commands.events import EventListCommand, MakeEventCommand, MakeListenerCommand
    from piravel.console.commands.cache import CacheClearCommand, CacheForgetCommand, CacheTableCommand
    from piravel.console.commands.queue import (MakeJobCommand, QueueClearCommand, QueueFailedCommand, QueueFailedTableCommand,
                                                QueueFlushCommand, QueueForgetCommand, QueueListenCommand, QueueRestartCommand,
                                                QueueRetryCommand, QueueTableCommand, QueueWorkCommand)
    from piravel.console.commands.storage import StorageLinkCommand, StorageUnlinkCommand
    from piravel.console.commands.hosting import InstallApacheCommand
    from piravel.console.commands.notifications import MakeNotificationCommand, NotificationsTableCommand
    from piravel.console.commands.schedule import (ScheduleClearCacheCommand, ScheduleListCommand, ScheduleRunCommand,
                                                   ScheduleTestCommand, ScheduleWorkCommand)
    from piravel.console.commands.make.simple import MakeFactoryCommand
    from piravel.console.commands.tinker import TinkerCommand
    from piravel.console.commands.auth import (
        AuthClearResetsCommand,
        InstallApiCommand,
        KeyGenerateCommand,
        MakeAuthCommand,
        PassportClientCommand,
        PassportInstallCommand,
        SessionTableCommand,
    )

    stdout, stderr = io.StringIO(), io.StringIO()
    app = ConsoleApplication("Test", "0", Output(stdout, stderr, color=False))
    app._discovered = True
    app.add(MakeControllerCommand, MakeMigrationCommand, MakeModelCommand, MakeRequestCommand,
            MakeResourceCommand, MakePolicyCommand, MakeMiddlewareCommand, MakeCommandCommand,
            MakeViewCommand, MakeSeederCommand, RouteListCommand, MigrateCommand, MigrateRollbackCommand,
            MigrateResetCommand, MigrateRefreshCommand, MigrateFreshCommand, MigrateStatusCommand, DbSeedCommand,
            MakeComponentCommand, ViewClearCommand, ViewCacheCommand, KeyGenerateCommand, MakeAuthCommand,
            InstallApiCommand, PassportInstallCommand, PassportClientCommand, AuthClearResetsCommand,
            SessionTableCommand, MakeMailCommand, MailPublishCommand, MakeEventCommand, MakeListenerCommand,
            EventListCommand, CacheClearCommand, CacheForgetCommand, CacheTableCommand,
            MakeJobCommand, QueueWorkCommand, QueueListenCommand, QueueTableCommand, QueueFailedTableCommand,
            QueueFailedCommand, QueueRetryCommand, QueueForgetCommand, QueueFlushCommand, QueueClearCommand, QueueRestartCommand,
            StorageLinkCommand, StorageUnlinkCommand, InstallApacheCommand, MakeNotificationCommand, NotificationsTableCommand,
            ScheduleRunCommand, ScheduleListCommand, ScheduleWorkCommand, ScheduleTestCommand, ScheduleClearCacheCommand,
            MakeFactoryCommand, TinkerCommand)
    return app, stdout, stderr

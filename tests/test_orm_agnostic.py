"""The core works with any ORM, or none (docs/design.md, section 16)."""

import subprocess
import sys
import textwrap

import pytest
from starlette.testclient import TestClient

BLOCK_SNAKEORM = """
import sys
from importlib.abc import MetaPathFinder


class NoSnakeorm(MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "snakeorm" or name.startswith("snakeorm."):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


sys.meta_path.insert(0, NoSnakeorm())
"""


def write(project, relativePath, content):
    file = project / relativePath
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(textwrap.dedent(content), encoding="utf-8")


def test_an_app_boots_and_serves_without_snakeorm(project):
    write(project, "bootstrap/providers.py", "dontDiscover = ['snakeorm']\nproviders = []\n")
    write(project, "config/cache.py", "config = {'default': 'file', 'stores': {'file': {'driver': 'file', 'path': 'storage/framework/cache'}}}\n")
    write(project, "routes/web.py", """
        from piravel import Cache, Route, view

        Route.get('/', lambda: view('welcome', {'appName': 'NoOrm', 'message': Cache.remember('n', 60, lambda: 'cached')}))
    """)
    script = BLOCK_SNAKEORM + textwrap.dedent(f"""
        from pathlib import Path

        from starlette.testclient import TestClient

        from piravel.support.project import projectApplication

        app = projectApplication(Path({str(project)!r}), fresh=True).boot()
        response = TestClient(app.asgi()).get('/')
        assert response.status_code == 200, response.text
        assert 'NoOrm' in response.text and 'cached' in response.text, response.text
        assert not any(name == 'snakeorm' or name.startswith('snakeorm.') for name in sys.modules)
        print('served without snakeorm')
    """)
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=str(project))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "served without snakeorm" in result.stdout


def test_importing_piravel_does_not_import_an_orm():
    script = "import sys, piravel, piravel_auth\nprint([name for name in sys.modules if name.startswith('snakeorm')])"
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"


class Planet:
    """A record from some other ORM: all route binding needs is resolveRouteBinding."""

    known = {"earth": "Earth", "mars": "Mars"}

    def __init__(self, name):
        self.name = name

    @classmethod
    def resolveRouteBinding(cls, value, field=None):
        return cls(cls.known[value]) if value in cls.known else None


def test_route_binding_works_for_any_class_with_resolve_route_binding(project):
    from piravel import Route
    from piravel.support.project import projectApplication

    write(project, "bootstrap/providers.py", "dontDiscover = ['*']\nproviders = []\n")
    app = projectApplication(project, fresh=True).boot()

    def show(planet: Planet):
        return planet.name

    Route.get("/planets/{planet}", show)
    client = TestClient(app.asgi())
    assert client.get("/planets/mars").text == "Mars"
    assert client.get("/planets/pluto").status_code == 404


class RowMissing(Exception):
    pass


def test_another_orms_not_found_exception_answers_404(project):
    from piravel import Route
    from piravel.http.exceptions import NotFound
    from piravel.support.project import projectApplication

    write(project, "bootstrap/providers.py", "dontDiscover = ['*']\nproviders = []\n")
    app = projectApplication(project, fresh=True).boot()
    NotFound.register(RowMissing)

    def find():
        raise RowMissing("No row 7")

    Route.get("/rows/7", find)
    response = TestClient(app.asgi()).get("/rows/7", headers={"accept": "application/json"})
    assert response.status_code == 404
    assert response.json()["message"] == "No row 7"


def test_a_database_feature_without_a_database_package_says_what_to_do(project):
    from piravel.database import Database, NoDatabaseConfigured
    from piravel.support.project import projectApplication

    write(project, "bootstrap/providers.py", "dontDiscover = ['*']\nproviders = []\n")
    projectApplication(project, fresh=True).boot()
    assert not Database.hasConnections()
    with pytest.raises(NoDatabaseConfigured, match="snakeorm.piravel.DatabaseServiceProvider"):
        Database.connection(needed="The database cache store")
    with pytest.raises(NoDatabaseConfigured):
        Database.refresher()


def test_another_orm_plugs_in_through_its_own_provider(project):
    from piravel.database import Database
    from piravel.support.project import projectApplication

    write(project, "app/Providers/FakeOrmProvider.py", """
        from piravel.database import Database


        class Table:
            def __init__(self, name):
                self.name = name


        class Connection:
            def table(self, name):
                return Table(name)


        class FakeOrmProvider:
            def __init__(self, app):
                self.app = app

            def register(self):
                Database.resolveConnectionsUsing(lambda name=None: Connection())

            def boot(self):
                pass
    """)
    write(project, "bootstrap/providers.py",
          "dontDiscover = ['*']\nproviders = ['app.Providers.FakeOrmProvider.FakeOrmProvider']\n")
    projectApplication(project, fresh=True).boot()
    assert Database.connection().table("users").name == "users"


def test_discovered_providers_load_unless_the_app_turns_them_off(project):
    from piravel.foundation.application import discoverProviders

    assert any(provider.__module__ == "snakeorm.piravel" for provider in discoverProviders())
    assert discoverProviders(["snakeorm"]) == []
    assert discoverProviders(["*"]) == []
    assert discoverProviders([], ["snakeorm.piravel.DatabaseServiceProvider"]) == []

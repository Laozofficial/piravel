"""[tool.venom.paths]: an app moves any kind of class, `venom make:*` writes it there, and Venom
finds it there again. Without the table every folder is Laravel's."""

import sys

import pytest

from tests.conftest import SKELETON  # noqa: F401  (the project fixture writes it)

MOVED = """
[project]
name = "moved"

[tool.venom.paths]
models = "src/domain/models"
controllers = "src/web/controllers"
policies = "src/auth/policies"
listeners = "src/listeners"
seeders = "db/seeders"
factories = "db/factories"
migrations = "db/migrations"
views = "templates"
tests = "spec"
"""


def run(console, *argv):
    app, stdout, stderr = console
    for stream in (stdout, stderr):
        stream.seek(0)
        stream.truncate()
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture
def moved(project, monkeypatch):
    (project / "pyproject.toml").write_text(MOVED, encoding="utf-8")
    monkeypatch.syspath_prepend(str(project))
    monkeypatch.chdir(project)
    yield project
    for name in [module for module in sys.modules if module.split(".")[0] in ("src", "db")]:
        sys.modules.pop(name, None)


def test_defaults_are_laravels_folders(project):
    from venom.support.paths import moduleFor, pathFor, relativeFor

    assert relativeFor("models", root=project) == "app/Models"
    assert relativeFor("migrations", root=project) == "database/migrations"
    assert relativeFor("scopes", root=project) == "app/Models/Scopes"
    assert pathFor("views", "home.fang.html", root=project) == (project / "resources/views/home.fang.html").resolve()
    assert moduleFor("policies", "PostPolicy", root=project) == "app.Policies.PostPolicy"


def test_generators_write_where_the_table_says(moved, console):
    project = moved
    cases = [
        (["make:model", "Post"], "src/domain/models/Post.py"),
        (["make:controller", "PostController"], "src/web/controllers/PostController.py"),
        (["make:policy", "PostPolicy", "--model=Post"], "src/auth/policies/PostPolicy.py"),
        (["make:seeder", "PostSeeder"], "db/seeders/PostSeeder.py"),
        (["make:factory", "PostFactory"], "db/factories/PostFactory.py"),
        (["make:view", "posts.index"], "templates/posts/index.fang.html"),
        (["make:component", "alert"], "templates/components/alert.fang.html"),
        (["make:listener", "SendWelcome"], "src/listeners/SendWelcome.py"),
    ]
    for argv, relativePath in cases:
        code, out, err = run(console, *argv)
        assert code == 0, (argv, out, err)
        assert (project / relativePath).is_file(), (argv, out)
        assert relativePath in out, (argv, out)
    code, out, err = run(console, "make:migration", "create_posts_table")
    assert code == 0, err
    assert len(list((project / "db/migrations").glob("*_create_posts_table.py"))) == 1
    assert "db/migrations/" in out
    assert not (project / "database").exists()
    assert not (project / "app/Models/Post.py").exists()

    # Generated imports follow the moved folders
    controller = (project / "src/web/controllers/PostController.py").read_text(encoding="utf-8")
    assert "from src.web.controllers.Controller import Controller" in controller
    assert (project / "src/web/controllers/Controller.py").is_file()
    policy = (project / "src/auth/policies/PostPolicy.py").read_text(encoding="utf-8")
    assert "from src.domain.models import User, Post" in policy
    # And the generated classes import
    module = __import__("src.web.controllers.PostController", fromlist=["PostController"])
    assert module.PostController.__name__ == "PostController"


def test_make_test_writes_into_the_tests_folder(moved, console):
    from venom.console.commands.make.simple import MakeTestCommand

    console[0].add(MakeTestCommand)
    code, out, err = run(console, "make:test", "PostTest")
    assert code == 0, err
    assert (moved / "spec/Feature/PostTest.py").is_file()
    code, out, err = run(console, "make:test", "MathTest", "--unit")
    assert code == 0, err
    assert (moved / "spec/Unit/MathTest.py").is_file()


def test_the_application_reads_the_same_table(moved):
    from venom.foundation.application import Application

    app = Application(moved)
    assert app.pathFor("models") == (moved / "src/domain/models").resolve()
    assert app.moduleFor("seeders", "DatabaseSeeder") == "db.seeders.DatabaseSeeder"


def test_policies_are_guessed_from_the_moved_folder(moved):
    from venom.auth import guessPolicy

    for relativePath, content in {
        "src/__init__.py": "", "src/domain/__init__.py": "", "src/domain/models/__init__.py": "",
        "src/auth/__init__.py": "", "src/auth/policies/__init__.py": "",
        "src/auth/policies/NotePolicy.py": "class NotePolicy:\n    pass\n",
    }.items():
        file = moved / relativePath
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    class Note:
        pass

    policy = guessPolicy(Note)
    assert policy is not None and policy.__module__ == "src.auth.policies.NotePolicy"


def test_a_table_that_cannot_work_is_refused(project):
    from venom.support.paths import PathsError, projectPaths

    for table, message in [
        ('scaffolds = "x"', "unknown kind [scaffolds]"),
        ('models = "../elsewhere"', "outside the project"),
        ('models = "src/my-models"', "valid identifier"),
    ]:
        (project / "pyproject.toml").write_text(f"[tool.venom.paths]\n{table}\n", encoding="utf-8")
        with pytest.raises(PathsError, match=message.replace("[", r"\[").replace("]", r"\]")):
            projectPaths(project)
    # A file kind may use any folder name
    (project / "pyproject.toml").write_text('[tool.venom.paths]\nviews = "my-templates"\n', encoding="utf-8")
    assert projectPaths(project)["views"] == "my-templates"


def test_scopes_follow_moved_models(project):
    from venom.support.paths import relativeFor

    (project / "pyproject.toml").write_text('[tool.venom.paths]\nmodels = "src/models"\n', encoding="utf-8")
    assert relativeFor("scopes", root=project) == "src/models/Scopes"


def test_refresh_database_migrates_and_seeds_from_moved_folders(moved, monkeypatch):
    import unittest

    from tests.test_refresh_database import MIGRATION, SEEDER
    from venom.testing import RefreshDatabase, TestCase
    from venomorm import DB

    for relativePath, content in {
        "db/__init__.py": "", "db/seeders/__init__.py": "",
        "db/seeders/DatabaseSeeder.py": SEEDER,
        "db/migrations/2026_01_01_000000_create_notes_table.py": MIGRATION,
    }.items():
        file = moved / relativePath
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
    monkeypatch.delenv("DB_CONNECTION", raising=False)
    monkeypatch.delenv("DB_DATABASE", raising=False)
    counts = []

    class SeededTest(TestCase, RefreshDatabase):
        seed = True

        def test_seeded(this):
            counts.append(DB.table('notes').count())

    class SeedByNameTest(TestCase, RefreshDatabase):
        def test_seed_by_name(this):
            this.seed("DatabaseSeeder")
            this.seed("DatabaseSeeder")
            counts.append(DB.table('notes').count())

    suite = unittest.TestSuite()
    for case in (SeededTest, SeedByNameTest):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    result = unittest.TextTestRunner(stream=open("nul" if sys.platform == "win32" else "/dev/null", "w")).run(suite)
    assert result.wasSuccessful(), result.errors + result.failures
    assert sorted(counts) == [1, 2]


def test_model_factory_is_found_in_the_moved_factories_folder(moved):
    from venom.foundation.application import Application
    from venomorm.factories import Factory, resolveFactory

    for relativePath, content in {
        "db/__init__.py": "", "db/factories/__init__.py": "",
        "db/factories/NoteFactory.py": (
            "from venomorm.factories import Factory\n\n\n"
            "class NoteFactory(Factory):\n    def definition(this):\n        return {'title': 'x'}\n"),
    }.items():
        file = moved / relativePath
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
    before = Factory.namespaces()
    try:
        Application(moved).boot()
        assert Factory.namespaces() == {"factories": "db.factories", "models": "src.domain.models"}
        assert type(resolveFactory("Note")).__name__ == "NoteFactory"
    finally:
        Factory.useNamespace(before["factories"])
        Factory.useModelNamespace(before["models"])

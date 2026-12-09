"""Feature and unit test support, modelled on Laravel's TestCase.

    class ExampleTest(TestCase):
        def test_home(this):
            this.get('/').assertStatus(200).assertSee('Welcome')
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from piravel.support.project import projectApplication


class TestResponse:
    def __init__(this, response: Any) -> None:
        this.response = response
        this.status = response.status_code
        this.text = response.text

    def json(this, key: str | None = None) -> Any:
        data = this.response.json()
        return data if key is None else data.get(key)

    def assertStatus(this, status: int) -> "TestResponse":
        assert this.status == status, f"Expected status {status} but received {this.status}.\n{this.text[:500]}"
        return this

    def assertOk(this) -> "TestResponse":
        return this.assertStatus(200)

    def assertCreated(this) -> "TestResponse":
        return this.assertStatus(201)

    def assertNoContent(this) -> "TestResponse":
        return this.assertStatus(204)

    def assertNotFound(this) -> "TestResponse":
        return this.assertStatus(404)

    def assertForbidden(this) -> "TestResponse":
        return this.assertStatus(403)

    def assertUnauthorized(this) -> "TestResponse":
        return this.assertStatus(401)

    def assertRedirect(this, location: str | None = None) -> "TestResponse":
        assert this.status in (301, 302, 303, 307, 308), f"Expected a redirect but received {this.status}."
        if location is not None:
            actual = this.response.headers.get("location") or ""
            matches = actual == location or (location.startswith("/") and actual.endswith(location))
            assert matches, f"Expected redirect to {location} but it went to {actual}."
        return this

    def assertSee(this, text: str) -> "TestResponse":
        assert text in this.text, f"Could not find [{text}] in the response."
        return this

    def assertDontSee(this, text: str) -> "TestResponse":
        assert text not in this.text, f"Found [{text}] in the response but it should not be there."
        return this

    def assertJson(this, expected: dict) -> "TestResponse":
        data = this.response.json()
        for key, value in expected.items():
            assert data.get(key) == value, f"Expected JSON key [{key}] to be {value!r}, got {data.get(key)!r}."
        return this

    def assertJsonPath(this, path: str, value: Any) -> "TestResponse":
        current = this.response.json()
        for part in path.split("."):
            current = current[int(part)] if isinstance(current, list) else current[part]
        assert current == value, f"Expected [{path}] to be {value!r}, got {current!r}."
        return this

    def assertHeader(this, name: str, value: str | None = None) -> "TestResponse":
        assert name.lower() in this.response.headers, f"Header [{name}] is missing."
        if value is not None:
            assert this.response.headers[name] == value
        return this

    def assertUnprocessable(this) -> "TestResponse":
        return this.assertStatus(422)

    def assertJsonValidationErrors(this, keys: str | list[str] | dict[str, str]) -> "TestResponse":
        errors = this.response.json().get("errors", {})
        wanted = keys if isinstance(keys, (list, dict)) else [keys]
        for key in wanted:
            assert key in errors, f"Failed to find a validation error for [{key}]. Errors: {list(errors)}"
            if isinstance(keys, dict):
                assert any(keys[key] in message for message in errors[key]), (
                    f"Expected [{key}] to carry {keys[key]!r}, got {errors[key]!r}.")
        return this

    def assertJsonMissingValidationErrors(this, keys: str | list[str] | None = None) -> "TestResponse":
        errors = this.response.json().get("errors", {}) if this.response.headers.get("content-type", "").startswith("application/json") else {}
        for key in ([keys] if isinstance(keys, str) else (keys or list(errors))):
            assert key not in errors, f"Found an unexpected validation error for [{key}]: {errors[key]!r}"
        return this

    def assertValid(this, keys: str | list[str] | None = None) -> "TestResponse":
        if this.status == 422:
            return this.assertJsonMissingValidationErrors(keys)
        session = this._sessionErrors()
        for key in ([keys] if isinstance(keys, str) else (keys or list(session))):
            assert key not in session, f"Found an unexpected validation error for [{key}] in the session."
        return this

    def assertInvalid(this, keys: str | list[str] | dict[str, str]) -> "TestResponse":
        if this.status == 422:
            return this.assertJsonValidationErrors(keys)
        return this.assertSessionHasErrors(keys)

    def assertSessionHasErrors(this, keys: str | list[str] | dict[str, str]) -> "TestResponse":
        errors = this._sessionErrors()
        wanted = keys if isinstance(keys, (list, dict)) else [keys]
        for key in wanted:
            assert key in errors, f"Session is missing an error for [{key}]. Errors: {list(errors)}"
            if isinstance(keys, dict):
                assert any(keys[key] in message for message in errors[key]), (
                    f"Expected [{key}] to carry {keys[key]!r}, got {errors[key]!r}.")
        return this

    def assertSessionHasNoErrors(this) -> "TestResponse":
        errors = this._sessionErrors()
        assert not errors, f"Session has unexpected errors: {errors!r}"
        return this

    def assertSessionHas(this, key: str, value: Any = None) -> "TestResponse":
        data = this._sessionData()
        assert key in data, f"Session is missing [{key}]."
        if value is not None:
            assert data[key] == value, f"Expected session [{key}] to be {value!r}, got {data[key]!r}."
        return this

    def _sessionErrors(this) -> dict:
        return dict(this._sessionData().get("errors") or {})

    def _sessionData(this) -> dict:
        reader = getattr(this, "_sessionReader", None)
        return reader() if reader is not None else {}


class RefreshDatabase:
    """Mix into a TestCase so every test starts on a freshly migrated database, like Laravel's trait:

        class PostTest(TestCase, RefreshDatabase):
            seed = True   # also run DatabaseSeeder

    Unless the environment names another, the database is in-memory SQLite (Laravel's phpunit.xml
    default), so tests never touch database/database.sqlite.
    """

    seed: bool = False


class TestCase(unittest.TestCase):
    """Boots the application once per test and gives Laravel's HTTP helpers."""

    baseUrl: str = "http://testserver"
    # Environment for the tests, like the <env> lines of Laravel's phpunit.xml. Values already set win.
    environment: dict[str, str] = {}

    def setUp(this) -> None:
        super().setUp()
        import os

        defaults = {"APP_ENV": "testing", **this.environment}
        if isinstance(this, RefreshDatabase):
            defaults = {"DB_CONNECTION": "sqlite", "DB_DATABASE": ":memory:", **defaults}
        for key, value in defaults.items():
            os.environ.setdefault(key, value)
        # A new app from bootstrap/app.py for every test, as Laravel's createApplication() does.
        # Reusing one booted app would keep the first test's config, database included.
        this.app = projectApplication(Path.cwd(), fresh=True)
        this.client = TestClient(this.app.asgi(), raise_server_exceptions=False)
        this._headers: dict[str, str] = {}
        if isinstance(this, RefreshDatabase):
            this.refreshDatabase()

    def refreshDatabase(this) -> None:
        """Drop every table, run every migration, and seed when the test class asks for it."""
        import os

        from snakeorm import Migrator

        if os.environ.get("APP_ENV") == "production":
            raise RuntimeError("RefreshDatabase drops every table, so it will not run with APP_ENV=production.")

        Migrator(this.app.databasePath("migrations"), output=lambda *_messages: None).fresh()
        if getattr(this, "seed", False):
            import importlib

            # Run in this process on this connection: an in-memory database lives only here
            seeders = importlib.import_module("database.seeders.DatabaseSeeder")
            seeders.DatabaseSeeder().run()

    def withHeaders(this, headers: dict[str, str]) -> "TestCase":
        this._headers.update(headers)
        return this

    def withToken(this, token: str) -> "TestCase":
        return this.withHeaders({"Authorization": f"Bearer {token}"})

    def actingAs(this, user: Any, guard: str | None = None) -> "TestCase":
        """Log a user in for the requests that follow, through the session cookie."""
        from piravel_auth.manager import manager

        store = this.app.sessions.store()
        from piravel.session import Session

        session = Session(store).start()
        scope = manager.forRequest(None, session, None)
        scope.guard(guard).login(user)
        session.save()
        this.client.cookies.set(this.app.sessions.cookieName, this.app.sessions.cookieValue(session))
        return this

    def withSession(this, data: dict) -> "TestCase":
        from piravel.session import Session

        session = Session(this.app.sessions.store()).start()
        session.put(data)
        session.save()
        this.client.cookies.set(this.app.sessions.cookieName, this.app.sessions.cookieValue(session))
        return this

    def get(this, uri: str, headers: dict | None = None) -> TestResponse:
        return this._wrap(this.client.get(uri, headers={**this._headers, **(headers or {})}, follow_redirects=False))

    def post(this, uri: str, data: dict | None = None, headers: dict | None = None, files: dict | None = None) -> TestResponse:
        return this._wrap(this.client.post(uri, data=data, files=files, headers={**this._headers, **(headers or {})},
                                           follow_redirects=False))

    def _wrap(this, response: Any) -> TestResponse:
        wrapped = TestResponse(response)
        wrapped._sessionReader = this._readSession
        return wrapped

    def _readSession(this) -> dict:
        """The session the last response left behind, read straight from its store."""
        from piravel.session import Session

        raw = this.client.cookies.get(this.app.sessions.cookieName)
        if not raw or this.app.sessions is None:
            return {}
        identifier = this.app.sessions.signer.unsign(raw)
        if not identifier:
            return {}
        return dict(this.app.sessions.store().read(identifier) or {})

    def put(this, uri: str, data: dict | None = None, headers: dict | None = None) -> TestResponse:
        return this._wrap(this.client.put(uri, data=data, headers={**this._headers, **(headers or {})}, follow_redirects=False))

    def patch(this, uri: str, data: dict | None = None, headers: dict | None = None) -> TestResponse:
        return this._wrap(this.client.patch(uri, data=data, headers={**this._headers, **(headers or {})}, follow_redirects=False))

    def delete(this, uri: str, headers: dict | None = None) -> TestResponse:
        return this._wrap(this.client.delete(uri, headers={**this._headers, **(headers or {})}, follow_redirects=False))

    def _json(this, method: str, uri: str, data: dict | None, headers: dict | None) -> TestResponse:
        merged = {"Accept": "application/json", **this._headers, **(headers or {})}
        return this._wrap(this.client.request(method, uri, json=data, headers=merged, follow_redirects=False))

    def getJson(this, uri: str, headers: dict | None = None) -> TestResponse:
        return this._json("GET", uri, None, headers)

    def postJson(this, uri: str, data: dict | None = None, headers: dict | None = None) -> TestResponse:
        return this._json("POST", uri, data, headers)

    def putJson(this, uri: str, data: dict | None = None, headers: dict | None = None) -> TestResponse:
        return this._json("PUT", uri, data, headers)

    def patchJson(this, uri: str, data: dict | None = None, headers: dict | None = None) -> TestResponse:
        return this._json("PATCH", uri, data, headers)

    def deleteJson(this, uri: str, headers: dict | None = None) -> TestResponse:
        return this._json("DELETE", uri, None, headers)

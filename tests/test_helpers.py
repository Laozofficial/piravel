"""The helpers added to match Laravel's helpers page: paths, asset, to_route, request, app, and the value helpers."""

from pathlib import Path

import pytest

from venom import (app, app_path, asset, base_path, blank, config_path, database_path, filled, lang_path,
                   optional, public_path, request, rescue, resource_path, retry, storage_path, tap, value, with_)
from venom.foundation.application import Application


def test_paths_point_into_the_project(project):
    Application(project)
    root = Path(project)
    assert Path(base_path()) == root and Path(base_path("routes/web.py")) == root / "routes/web.py"
    assert Path(app_path("Models")) == root / "app/Models"
    assert Path(config_path("app.py")) == root / "config/app.py"
    assert Path(database_path()) == root / "database"
    assert Path(lang_path("en")) == root / "lang/en"
    assert Path(public_path("robots.txt")) == root / "public/robots.txt"
    assert Path(resource_path("views")) == root / "resources/views"
    assert Path(storage_path("logs")) == root / "storage/logs"
    assert isinstance(app(), Application)


def test_asset_uses_the_asset_url_when_set(project, monkeypatch):
    from venom.support import config as configModule

    Application(project)
    from venom import url

    assert asset("/css/app.css") == url("css/app.css")
    monkeypatch.setattr(configModule, "config", lambda key, default=None: "https://cdn.example.com/"
                        if key == "app.asset_url" else default)
    assert asset("css/app.css") == "https://cdn.example.com/css/app.css"


def test_request_outside_a_request_is_none():
    assert request() is None and request("email", "fallback") == "fallback"


def test_blank_and_filled():
    for empty in (None, "", "   ", [], {}, ()):
        assert blank(empty) and not filled(empty)
    for something in (0, False, 0.0, "0", [0], {"a": 1}, "venom"):
        assert filled(something) and not blank(something)


def test_value_with_optional_and_tap():
    assert value(5) == 5 and value(lambda: 6) == 6 and value(lambda x: x * 2, 4) == 8
    assert with_(5) == 5 and with_(5, lambda x: x + 1) == 6
    assert optional(None).address is None and optional(None)["key"] is None and not optional(None)
    assert optional({"a": 1})["a"] == 1 and optional({"a": 1})["missing"] is None
    assert optional(None, lambda x: x.name) is None and optional("ada", str.upper) == "ADA"

    items = []
    assert tap(items, lambda target: target.append(1)) is items and items == [1]
    assert tap(items).append(2) is items and items == [1, 2]


def test_retry_gives_up_after_the_attempts():
    seen = []

    def flaky(attempt):
        seen.append(attempt)
        if attempt < 3:
            raise ValueError("not yet")
        return "done"

    assert retry(3, flaky) == "done" and seen == [1, 2, 3]
    with pytest.raises(ValueError):
        retry(2, lambda attempt: (_ for _ in ()).throw(ValueError("always")))
    stopped = []
    with pytest.raises(KeyError):
        retry(5, lambda attempt: stopped.append(attempt) or (_ for _ in ()).throw(KeyError("x")),
              when=lambda error: not isinstance(error, KeyError))
    assert stopped == [1]
    assert retry([0, 0], lambda attempt: attempt if attempt == 3 else 1 / 0) == 3


def test_rescue_reports_and_returns_the_fallback(monkeypatch):
    from venom.support import helpers

    reported = []
    monkeypatch.setitem(helpers.__dict__, "report", lambda error: reported.append(error))
    assert rescue(lambda: 1 / 0, "fallback") == "fallback" and len(reported) == 1
    assert rescue(lambda: 1 / 0, lambda error: type(error).__name__, report=False) == "ZeroDivisionError"
    assert len(reported) == 1
    assert rescue(lambda: "fine") == "fine"

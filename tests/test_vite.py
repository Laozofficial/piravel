"""@vite: tags for the dev server while it runs, and for the built files after `npm run build`."""

import json

import pytest
from starlette.testclient import TestClient

from venom import Fang, Vite, ViteError
from venom.foundation.application import Application

BUILT = "http://shop.test"

MANIFEST = {
    "resources/js/app.js": {
        "file": "assets/app-4ed993c7.js", "src": "resources/js/app.js", "isEntry": True,
        "imports": ["_vendor-9d1a2b3c.js"], "css": ["assets/app-11aa22bb.css"],
    },
    "_vendor-9d1a2b3c.js": {"file": "assets/vendor-9d1a2b3c.js", "imports": ["_shared-77ee88ff.js"]},
    "_shared-77ee88ff.js": {"file": "assets/shared-77ee88ff.js", "css": ["assets/shared-55cc66dd.css"]},
    "resources/css/app.css": {"file": "assets/app-0f0f0f0f.css", "src": "resources/css/app.css", "isEntry": True},
    "resources/images/logo.png": {"file": "assets/logo-abc12345.png", "src": "resources/images/logo.png"},
}


@pytest.fixture(autouse=True)
def freshVite():
    Vite.flush()
    yield
    Vite.flush()


@pytest.fixture(autouse=True)
def appUrl(project, monkeypatch):
    """Built files are linked from the app's own address."""
    monkeypatch.setenv("APP_URL", BUILT)
    Application(project).boot()


def build(project, manifest=MANIFEST, directory="build"):
    folder = project / "public" / directory
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_built_tags_come_from_the_manifest_in_loading_order(project):
    build(project)
    tags = str(Vite(["resources/css/app.css", "resources/js/app.js"]))
    assert tags == (
        '<link rel="modulepreload" href="http://shop.test/build/assets/vendor-9d1a2b3c.js" />'
        '<link rel="modulepreload" href="http://shop.test/build/assets/shared-77ee88ff.js" />'
        '<link rel="stylesheet" href="http://shop.test/build/assets/app-0f0f0f0f.css" />'
        '<link rel="stylesheet" href="http://shop.test/build/assets/shared-55cc66dd.css" />'
        '<link rel="stylesheet" href="http://shop.test/build/assets/app-11aa22bb.css" />'
        '<script type="module" src="http://shop.test/build/assets/app-4ed993c7.js"></script>')


def test_the_dev_server_wins_while_it_runs(project):
    build(project)
    (project / "public" / "hot").write_text("http://localhost:5173\n", encoding="utf-8")
    assert Vite.isRunningHot()
    assert str(Vite(["resources/css/app.css", "resources/js/app.js"])) == (
        '<script type="module" src="http://localhost:5173/@vite/client"></script>'
        '<link rel="stylesheet" href="http://localhost:5173/resources/css/app.css" />'
        '<script type="module" src="http://localhost:5173/resources/js/app.js"></script>')
    assert Vite.asset("resources/images/logo.png") == "http://localhost:5173/resources/images/logo.png"
    assert "http://localhost:5173/@react-refresh" in Vite.reactRefresh()
    assert Vite.manifestHash() is None


def test_asset_react_refresh_and_hash_after_a_build(project):
    build(project)
    assert Vite.asset("resources/images/logo.png") == BUILT + "/build/assets/logo-abc12345.png"
    assert Vite.reactRefresh() == ""
    firstHash = Vite.manifestHash()
    assert firstHash and len(firstHash) == 32


def test_missing_build_and_missing_entry_say_what_to_run(project):
    with pytest.raises(ViteError, match="npm run dev"):
        Vite("resources/js/app.js")
    build(project)
    with pytest.raises(ViteError, match=r"Unable to find \[resources/js/admin.js\]"):
        Vite("resources/js/admin.js")
    with pytest.raises(ViteError, match="needs the files to load"):
        Vite()


def test_build_directory_nonce_and_tag_attributes(project):
    build(project, {"resources/js/app.js": {"file": "app.js", "css": ["app.css"]}}, directory="bundle")
    Vite.useBuildDirectory("bundle").useScriptTagAttributes({"defer": True, "data-turbo-track": "reload", "async": False})
    Vite.useStyleTagAttributes(lambda source, url: {"data-source": source})
    nonce = Vite.useCspNonce("abc123")
    assert nonce == Vite.cspNonce() == "abc123"
    assert str(Vite.withEntryPoints(["resources/js/app.js"])) == (
        '<link rel="stylesheet" href="http://shop.test/bundle/app.css" nonce="abc123" data-source="app.css" />'
        '<script type="module" src="http://shop.test/bundle/app.js" nonce="abc123" defer data-turbo-track="reload"></script>')
    assert len(Vite.useCspNonce()) >= 30


def test_the_manifest_is_read_again_after_a_new_build(project):
    import os

    build(project, {"resources/js/app.js": {"file": "old.js"}})
    assert "old.js" in Vite("resources/js/app.js")
    build(project, {"resources/js/app.js": {"file": "new.js"}})
    manifestPath = project / "public" / "build" / "manifest.json"
    os.utime(manifestPath, (manifestPath.stat().st_atime, manifestPath.stat().st_mtime + 5))
    assert "new.js" in Vite("resources/js/app.js")


def test_the_directive_in_a_page_and_without_vite(project):
    build(project)
    (project / "resources/views/page.fang.html").write_text(
        "<head>@viteReactRefresh @vite(['resources/css/app.css', 'resources/js/app.js'])</head>"
        "<script>const user = @js($user);</script>@session('status')<p>{{ $value }}</p>@endsession"
        "<x-dynamic-component :component=\"$which\" />@lang('messages.welcome', ['name' => 'Ada'])",
        encoding="utf-8")
    (project / "resources/views/components").mkdir()
    (project / "resources/views/components/badge.fang.html").write_text("<b>badge</b>", encoding="utf-8")
    (project / "lang/en").mkdir(parents=True)
    (project / "lang/en/messages.py").write_text("translations = {'welcome': 'Welcome, :name'}\n", encoding="utf-8")
    (project / "routes/web.py").write_text(
        "from venom import Route, view\n\n"
        "Route.get('/page', lambda: view('page', {'user': {'name': 'Ada'}, 'which': 'badge'}))\n", encoding="utf-8")
    client = TestClient(Application(project).asgi())
    body = client.get("/page").text
    assert '<script type="module" src="http://shop.test/build/assets/app-4ed993c7.js"></script>' in body
    assert "const user = JSON.parse('{\"name\": \"Ada\"}');" in body
    assert "<b>badge</b>Welcome, Ada" in body
    assert "<p>" not in body
    assert Fang.renderString("{{ Vite.asset('resources/images/logo.png') }}") == (
        "http://shop.test/build/assets/logo-abc12345.png")
    Vite.withoutVite()
    assert Fang.renderString("[@vite('resources/js/app.js')@viteReactRefresh]") == "[]"

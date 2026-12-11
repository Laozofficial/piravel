"""Vite: the page's <script> and <link> tags for the CSS and JavaScript Vite builds.

    @vite(['resources/css/app.css', 'resources/js/app.js'])

While `npm run dev` runs, Vite's plugin writes its address to public/hot and the tags point at
that dev server, so a saved file shows in the browser at once. After `npm run build` the tags
point at the hashed files listed in public/build/manifest.json.

    from venom import Vite
    Vite.useBuildDirectory('bundle').useCspNonce()
    Vite.asset('resources/images/logo.png')
"""

from __future__ import annotations

import html
import json
import secrets
from pathlib import Path
from typing import Any, Callable

from fang import HtmlString

STYLE_EXTENSIONS = (".css", ".less", ".sass", ".scss", ".styl", ".stylus", ".pcss", ".postcss")

TagAttributes = dict[str, Any] | Callable[[str, str], dict[str, Any]]


class ViteError(Exception):
    """Raised when @vite cannot find what it was asked for; the message says what to run."""


class ViteManager:
    def __init__(this) -> None:
        this.hotFilePath: Path | None = None
        this.buildDirectory = "build"
        this.manifestFilename = "manifest.json"
        this.nonce: str | None = None
        this.scriptTagAttributes: list[TagAttributes] = []
        this.styleTagAttributes: list[TagAttributes] = []
        this.entryPoints: list[str] = []
        this.silenced = False
        this._manifests: dict[Path, tuple[float, dict[str, Any]]] = {}

    # Configuration ---------------------------------------------------------------------------

    def useHotFile(this, path: str | Path) -> "ViteManager":
        this.hotFilePath = Path(path)
        return this

    def useBuildDirectory(this, directory: str) -> "ViteManager":
        this.buildDirectory = directory.strip("/")
        return this

    def useManifestFilename(this, filename: str) -> "ViteManager":
        this.manifestFilename = filename
        return this

    def withEntryPoints(this, entryPoints: list[str] | str) -> "ViteManager":
        """The files `@vite` with no arguments (and str(Vite)) should load."""
        this.entryPoints = _asList(entryPoints)
        return this

    def useCspNonce(this, nonce: str | None = None) -> str:
        """Put a nonce on every tag, for a Content-Security-Policy header. Returns the nonce."""
        this.nonce = nonce or secrets.token_urlsafe(30)
        return this.nonce

    def cspNonce(this) -> str | None:
        return this.nonce

    def useScriptTagAttributes(this, attributes: TagAttributes) -> "ViteManager":
        """Extra attributes for every <script>: a dict, or a function given (source, url)."""
        this.scriptTagAttributes.append(attributes)
        return this

    def useStyleTagAttributes(this, attributes: TagAttributes) -> "ViteManager":
        this.styleTagAttributes.append(attributes)
        return this

    def withoutVite(this) -> "ViteManager":
        """Write no tags at all. Tests use it so a page renders without a build."""
        this.silenced = True
        return this

    def flush(this) -> "ViteManager":
        """Back to the defaults: build folder, hot file, nonce, tag attributes and the read manifests."""
        this.__init__()
        return this

    # Where things are ------------------------------------------------------------------------

    def hotFile(this) -> Path:
        return this.hotFilePath or _publicPath("hot")

    def isRunningHot(this) -> bool:
        """True while `npm run dev` is running."""
        return this.hotFile().is_file()

    def hotAsset(this, asset: str) -> str:
        devServer = this.hotFile().read_text(encoding="utf-8").strip().rstrip("/")
        return f"{devServer}/{asset.lstrip('/')}"

    def manifestPath(this, buildDirectory: str | None = None) -> Path:
        return _publicPath(buildDirectory or this.buildDirectory, this.manifestFilename)

    def manifest(this, buildDirectory: str | None = None) -> dict[str, Any]:
        path = this.manifestPath(buildDirectory)
        if not path.is_file():
            raise ViteError(
                f"Vite manifest not found at {path}. Run `npm run dev` while you work, "
                "or `npm run build` before you deploy.")
        modified = path.stat().st_mtime
        cached = this._manifests.get(path)
        if cached is None or cached[0] != modified:
            cached = (modified, json.loads(path.read_text(encoding="utf-8")))
            this._manifests[path] = cached
        return cached[1]

    def manifestHash(this, buildDirectory: str | None = None) -> str | None:
        """A fingerprint of the build, or None while the dev server runs. It changes on every build."""
        import hashlib

        if this.isRunningHot() or not this.manifestPath(buildDirectory).is_file():
            return None
        return hashlib.md5(this.manifestPath(buildDirectory).read_bytes()).hexdigest()

    def asset(this, asset: str, buildDirectory: str | None = None) -> str:
        """The URL of one file Vite handles: an image, a font, a script."""
        if this.isRunningHot():
            return this.hotAsset(asset)
        chunk = this._chunk(this.manifest(buildDirectory), asset)
        return this._builtUrl(chunk["file"], buildDirectory)

    # Tags ----------------------------------------------------------------------------------------

    def __call__(this, entryPoints: list[str] | str | None = None, buildDirectory: str | None = None) -> HtmlString:
        if this.silenced:
            return HtmlString("")
        entries = _asList(entryPoints) or list(this.entryPoints)
        if not entries:
            raise ViteError("@vite needs the files to load: @vite(['resources/css/app.css', 'resources/js/app.js']).")
        if this.isRunningHot():
            tags = [this._tag("@vite/client", this.hotAsset("@vite/client"))]
            tags += [this._tag(entry, this.hotAsset(entry)) for entry in entries]
            return HtmlString("".join(tags))
        return HtmlString("".join(this._builtTags(entries, buildDirectory)))

    def __str__(this) -> str:
        return str(this())

    def __html__(this) -> str:
        return str(this())

    def reactRefresh(this) -> HtmlString:
        """@viteReactRefresh: React's hot reload, needed before @vite while the dev server runs."""
        if this.silenced or not this.isRunningHot():
            return HtmlString("")
        return HtmlString(
            f'<script type="module"{this._nonceAttribute()}>\n'
            f"    import RefreshRuntime from '{this.hotAsset('@react-refresh')}'\n"
            "    RefreshRuntime.injectIntoGlobalHook(window)\n"
            "    window.$RefreshReg$ = () => {}\n"
            "    window.$RefreshSig$ = () => (type) => type\n"
            "    window.__vite_plugin_react_preamble_installed__ = true\n"
            "</script>")

    def _builtTags(this, entries: list[str], buildDirectory: str | None) -> list[str]:
        """Preloads first, then stylesheets, then scripts, each file once."""
        manifest = this.manifest(buildDirectory)
        preloads: dict[str, str] = {}
        styles: dict[str, str] = {}
        scripts: dict[str, str] = {}
        for entry in entries:
            chunk = this._chunk(manifest, entry)
            url = this._builtUrl(chunk["file"], buildDirectory)
            if _isStyle(chunk["file"]):
                styles.setdefault(url, this._tag(entry, url))
            else:
                scripts.setdefault(url, this._tag(entry, url))
            for imported in this._importedChunks(manifest, chunk):
                importedUrl = this._builtUrl(imported["file"], buildDirectory)
                preloads.setdefault(importedUrl, this._preloadTag(importedUrl))
                for stylesheet in imported.get("css", []):
                    stylesheetUrl = this._builtUrl(stylesheet, buildDirectory)
                    styles.setdefault(stylesheetUrl, this._tag(stylesheet, stylesheetUrl))
            for stylesheet in chunk.get("css", []):
                stylesheetUrl = this._builtUrl(stylesheet, buildDirectory)
                styles.setdefault(stylesheetUrl, this._tag(stylesheet, stylesheetUrl))
        return [*preloads.values(), *styles.values(), *scripts.values()]

    def _importedChunks(this, manifest: dict[str, Any], chunk: dict[str, Any]) -> list[dict[str, Any]]:
        """Every chunk this one imports, however deep, each once."""
        found: dict[str, dict[str, Any]] = {}
        waiting = list(chunk.get("imports", []))
        while waiting:
            name = waiting.pop(0)
            if name in found or name not in manifest:
                continue
            found[name] = manifest[name]
            waiting.extend(manifest[name].get("imports", []))
        return list(found.values())

    def _chunk(this, manifest: dict[str, Any], entry: str) -> dict[str, Any]:
        if entry not in manifest:
            raise ViteError(
                f"Unable to find [{entry}] in the Vite manifest. Add it to `input` in vite.config.js "
                "and run `npm run build` again.")
        return manifest[entry]

    def _builtUrl(this, file: str, buildDirectory: str | None) -> str:
        from venom.support.helpers import asset

        return asset(f"{buildDirectory or this.buildDirectory}/{file}")

    def _tag(this, source: str, url: str) -> str:
        if _isStyle(url) or _isStyle(source):
            attributes = {"rel": "stylesheet", "href": url, "nonce": this.nonce,
                          **_resolved(this.styleTagAttributes, source, url)}
            return f"<link{_writeAttributes(attributes)} />"
        attributes = {"type": "module", "src": url, "nonce": this.nonce,
                      **_resolved(this.scriptTagAttributes, source, url)}
        return f"<script{_writeAttributes(attributes)}></script>"

    def _preloadTag(this, url: str) -> str:
        return f"<link{_writeAttributes({'rel': 'modulepreload', 'href': url, 'nonce': this.nonce})} />"

    def _nonceAttribute(this) -> str:
        return f' nonce="{html.escape(this.nonce, quote=True)}"' if this.nonce else ""


def _publicPath(*parts: str) -> Path:
    from venom.support.project import basePath

    return basePath().joinpath("public", *parts)


def _asList(entryPoints: Any) -> list[str]:
    if not entryPoints:
        return []
    if isinstance(entryPoints, str):
        return [entryPoints]
    return [str(entry) for entry in entryPoints]


def _isStyle(path: str) -> bool:
    return path.split("?", 1)[0].lower().endswith(STYLE_EXTENSIONS)


def _resolved(attributeSets: list[TagAttributes], source: str, url: str) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for attributes in attributeSets:
        merged.update(attributes(source, url) if callable(attributes) else attributes)
    return merged


def _writeAttributes(attributes: dict[str, Any]) -> str:
    """True writes the bare name (`defer`), False and None leave the attribute out."""
    written = ""
    for name, value in attributes.items():
        if value is None or value is False:
            continue
        written += f" {name}" if value is True else f' {name}="{html.escape(str(value), quote=True)}"'
    return written


Vite = ViteManager()

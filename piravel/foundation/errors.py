"""The error page that teaches.

With APP_DEBUG on, an unhandled exception renders a page that says, in plain English, what went wrong
and how to fix it, then shows the stack with the project's own code open and the framework's frames
folded away. API clients get the same as JSON. With APP_DEBUG off, visitors see a plain 500 page.

An exception can teach on its own by carrying `explanation`, `solution` and `docsUrl` attributes.
Everything else goes through the Solutions registry, which knows the common beginner mistakes:

    from piravel.foundation.errors import Solutions

    Solutions.register(
        lambda error: isinstance(error, PaymentDeclined),
        explanation='The card was declined by the payment provider.',
        solution='Ask the customer for another card, or retry with a smaller amount.',
    )
"""

from __future__ import annotations

import html
import linecache
import os
import re
import sys
import sysconfig
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

DOCS = "https://github.com/Laozofficial/piravel/blob/main/docs"


@dataclass
class Solution:
    title: str
    explanation: str
    solution: str
    docsUrl: str | None = None
    command: str | None = None


@dataclass
class Frame:
    file: str
    line: int
    function: str
    code: list[tuple[int, str]] = field(default_factory=list)
    isApplication: bool = False

    @property
    def relativeFile(this) -> str:
        return this.file


class SolutionRegistry:
    def __init__(this) -> None:
        this.entries: list[tuple[Callable[[BaseException], Any], Callable[[BaseException], Solution]]] = []

    def register(this, matches: Callable[[BaseException], Any], explanation: str | Callable[[BaseException], str],
                 solution: str | Callable[[BaseException], str], title: str | Callable[[BaseException], str] | None = None,
                 docsUrl: str | None = None, command: str | Callable[[BaseException], str | None] | None = None,
                 builtIn: bool = False) -> None:
        """An app's own solutions are checked before the built-in ones; built-ins keep the order they were written in."""
        def build(error: BaseException) -> Solution:
            def text(value: Any) -> Any:
                return value(error) if callable(value) else value

            return Solution(text(title) or _headline(type(error).__name__), text(explanation), text(solution), docsUrl, text(command))

        if builtIn:
            this.entries.append((matches, build))
        else:
            this.entries.insert(0, (matches, build))

    def find(this, error: BaseException) -> Solution | None:
        explanation = getattr(error, "explanation", None)
        if isinstance(explanation, str) and explanation:
            return Solution(getattr(error, "title", None) or _headline(type(error).__name__), explanation,
                            getattr(error, "solution", "") or "", getattr(error, "docsUrl", None), getattr(error, "command", None))
        for matches, build in this.entries:
            try:
                if matches(error):
                    return build(error)
            except Exception:  # noqa: BLE001  (a broken matcher must never hide the real error)
                continue
        return None

    def clear(this) -> None:
        this.entries = []


Solutions = SolutionRegistry()


def _message(error: BaseException) -> str:
    return str(error)


def _missingModule(error: BaseException) -> str:
    return getattr(error, "name", None) or ""


def _registerDefaults() -> None:
    def register(*args: Any, **kwargs: Any) -> None:
        Solutions.register(*args, builtIn=True, **kwargs)

    register(lambda error: isinstance(error, ModuleNotFoundError) and _missingModule(error).startswith(("app.", "database.", "routes.", "config.")),
             title="A project file could not be imported",
             explanation=lambda error: f"Python looked for the module {_missingModule(error)} and found no file for it. Every dotted name "
                                       f"maps to a path: {_missingModule(error)} is {_missingModule(error).replace('.', '/')}.py under the project folder.",
             solution="Check the spelling and capitals of the import (Linux cares about capitals, Windows does not), and that the file "
                      "exists. Generators create files in the right place: piravel make:model, make:controller and friends.")
    register(lambda error: isinstance(error, ModuleNotFoundError),
             title="A package is not installed",
             explanation=lambda error: f"The code imports {_missingModule(error)}, but no package by that name is installed in the Python "
                                       f"environment that is running this app.",
             solution=lambda error: f"Install it into the project's virtual environment: python -m pip install {(_missingModule(error) or '').split('.')[0]}. "
                                    f"If it is installed, the app is probably running under a different Python; activate the project's .venv first.",
             command=lambda error: f"python -m pip install {(_missingModule(error) or '').split('.')[0]}")
    register(lambda error: "no such table" in _message(error) or ("relation" in _message(error) and "does not exist" in _message(error))
             or "doesn't exist" in _message(error) and "Table" in _message(error),
             title="The table does not exist yet",
             explanation="The query asked the database for a table it does not have. Tables come from migrations, and the migration "
                         "that creates this one has not run against this database.",
             solution="Run the migrations. If there is no migration for the table, create one with the model: "
                      "piravel make:model Post --migration, fill in the columns, then migrate.",
             command="piravel migrate")
    register(lambda error: "no such column" in _message(error) or "Unknown column" in _message(error)
             or ("column" in _message(error) and "does not exist" in _message(error)),
             title="The column does not exist",
             explanation="The query named a column the table does not have. Either the name is misspelled, or a migration that adds it has not run.",
             solution="Compare the name with the migration that created the table. To add a column, write a new migration "
                      "(piravel make:migration add_slug_to_posts_table) and run piravel migrate.",
             command="piravel migrate:status")
    register(lambda error: type(error).__name__ == "MassAssignmentException",
             title="The attribute is not fillable",
             explanation="Model.create() and fill() only accept attributes the model lists as fillable, so a form cannot set "
                         "columns like is_admin behind your back.",
             solution="Add the attribute to the model's fillable list, for example fillable = ['title', 'body'], or set it "
                      "directly with post.title = '...' before post.save().")
    register(lambda error: type(error).__name__ == "RelationNotFound",
             title="The relationship is not declared",
             explanation="Code asked the model for a relationship it does not declare. Relationships are class attributes on the model.",
             solution="Declare it on the model, for example comments = HasMany('Comment') or author = BelongsTo('User'), and check the "
                      "name used in with_(), load() and whenLoaded() matches it exactly.")
    register(lambda error: isinstance(error, AttributeError) and "has no attribute or relationship named" in _message(error),
             title="The model has no such attribute",
             explanation="The model was asked for an attribute that is neither a loaded column nor a declared relationship. "
                         "Columns only exist on a model once they come back from the database or are set on it.",
             solution="Check the column name in the migration, select it if the query limits columns, or declare the relationship on the model.")
    register(lambda error: type(error).__name__ in {"ViewNotFound", "TemplateNotFound"} or ("View [" in _message(error) and "not found" in _message(error)),
             title="The view file was not found",
             explanation="view('posts.index') looks for resources/views/posts/index.blade.html. Dots are folders.",
             solution="Create the file at that path, or fix the name passed to view(). piravel make:view posts.index creates it.")
    register(lambda error: type(error).__name__ == "BladeError",
             title="The template has an error",
             explanation="The Blade template could not be compiled or rendered. The message names the view and the line.",
             solution="Open the view at that line. Common causes: a missing @endif or @endforeach, a variable the controller did not pass, "
                      "or PHP syntax that has no Python meaning.")
    register(lambda error: isinstance(error, TypeError) and re.search(r"missing \d+ required positional argument", _message(error)) is not None
             and "this" not in _message(error),
             title="The action did not get an argument it needs",
             explanation=lambda error: f"{_message(error)}. Route parameters reach the action by name: Route.get('/posts/{{post}}', ...) "
                                       f"passes a parameter called post.",
             solution="Make the parameter names in the route and in the action's signature match, or give the parameter a default value.")
    register(lambda error: "APP_KEY" in _message(error) or "No application encryption key" in _message(error),
             title="The application key is missing",
             explanation="Sessions, cookies and encryption need APP_KEY in .env. A new project gets one; a copied .env may not have it.",
             solution="Generate one.", command="piravel key:generate")
    register(lambda error: type(error).__name__ == "NoDatabaseConfigured",
             title="No database package is installed",
             explanation="Piravel's core has no ORM of its own. A database package's service provider tells it where the "
                         "database is; SnakeORM's is discovered as soon as snakeorm is installed.",
             solution="Install SnakeORM, or register your own ORM's provider in bootstrap/providers.py (docs/design.md, section 16). "
                      "For a feature that needs no database, pick a driver without one: file, array or redis.",
             command='pip install "piravel[snakeorm]"')
    register(lambda error: isinstance(error, ImportError) and "is not part of piravel: it comes from the ORM" in _message(error),
             title="Database classes come from the ORM, not from piravel",
             explanation=lambda error: _message(error),
             solution="Import models, migrations, seeders and factories from snakeorm: `from snakeorm import Model, HasMany`.")
    register(lambda error: isinstance(error, LookupError) and "No factory found" in _message(error),
             title="The model has no factory",
             explanation="Model.factory() looks for database/factories/<Model>Factory.py.",
             solution="Generate it and fill in definition().", command=lambda error: f"piravel make:factory {_message(error).split(' ')[3].rstrip(':')}Factory")
    register(lambda error: type(error).__name__ == "StrayRequestException",
             title="A faked test made a real HTTP request",
             explanation="Http.preventStrayRequests() is on, and this request matched none of the patterns given to Http.fake().",
             solution="Add a pattern for this URL to Http.fake({...}), or allow real requests again with Http.allowStrayRequests().")
    register(lambda error: type(error).__name__ == "ConnectionException" and "http" in type(error).__module__,
             title="The remote server could not be reached",
             explanation="The HTTP client could not connect, or the request timed out before an answer came back.",
             solution="Check the URL and that the service is up. For slow services raise the limit with Http.timeout(30); "
                      "for flaky ones add Http.retry(3, 100).")
    register(lambda error: type(error).__name__ in {"OperationalError", "InterfaceError"} and any(word in _message(error).lower() for word in
             ("connection refused", "can't connect", "could not connect", "unable to open database", "access denied", "authentication failed")),
             title="The database could not be reached",
             explanation="The connection settings in config/database.py (read from .env) do not lead to a running database that accepts them.",
             solution="Check DB_CONNECTION, DB_HOST, DB_PORT, DB_DATABASE, DB_USERNAME and DB_PASSWORD in .env, and that the database "
                      "server is running. For SQLite, the database file's folder must exist.")
    register(lambda error: type(error).__name__ in {"IntegrityError"} and ("UNIQUE" in _message(error) or "Duplicate entry" in _message(error)
             or "duplicate key" in _message(error)),
             title="A unique column got a duplicate value",
             explanation="The table has a unique index, and the row being saved repeats a value another row already has.",
             solution="Validate first with the unique rule, Rule.unique('users').ignore(user), so the user sees a message instead of a 500.")
    register(lambda error: type(error).__name__ == "ValidationException",
             title="The input did not pass validation",
             explanation="Validation failures normally become a redirect or a 422 response. Seeing this page means one was raised "
                         "outside a request, for example in a command or a queued job.",
             solution="Catch ValidationException there and read error.errors(), or validate with Validator(...).fails() instead.")
    register(lambda error: isinstance(error, KeyError) and type(error) is KeyError,
             title="A key was not in the dict",
             explanation=lambda error: f"The code read the key {repr(error.args[0]) if error.args else ''} from a dict that does not have it.",
             solution="Use .get(key, default) when the key may be absent, or request.input('name') for form fields, which returns None "
                      "instead of failing.")
    register(lambda error: isinstance(error, RecursionError),
             title="A function kept calling itself",
             explanation="Something called itself until Python gave up. In a model this is often an accessor or event that saves the model again.",
             solution="Look for the repeating frame below; break the loop, or use saveQuietly() inside model events.")


_registerDefaults()


def _headline(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", " ", name).strip()


# Frames ---------------------------------------------------------------------------------------------

def _libraryRoots() -> list[str]:
    roots = set()
    for key in ("stdlib", "platstdlib", "purelib", "platlib"):
        path = sysconfig.get_paths().get(key)
        if path:
            roots.add(os.path.normcase(os.path.abspath(path)))
    for path in sys.path:
        if path and ("site-packages" in path or "dist-packages" in path):
            roots.add(os.path.normcase(os.path.abspath(path)))
    import piravel

    roots.add(os.path.normcase(os.path.dirname(os.path.abspath(piravel.__file__))))
    for packageName in ("piravel_console", "snakeorm", "piravel_blade", "piravel_auth", "piravel_validation", "starlette", "anyio"):
        module = sys.modules.get(packageName)
        if module is not None and getattr(module, "__file__", None):
            roots.add(os.path.normcase(os.path.dirname(os.path.abspath(module.__file__))))
    return sorted(roots, key=len, reverse=True)


def _projectRoot() -> str | None:
    try:
        from piravel.support.project import basePath

        return os.path.normcase(str(basePath()))
    except Exception:  # noqa: BLE001
        return None


def collectFrames(error: BaseException, context: int = 6) -> list[Frame]:
    roots = _libraryRoots()
    project = _projectRoot()
    frames: list[Frame] = []
    for summary in traceback.extract_tb(error.__traceback__):
        filename = summary.filename
        normalised = os.path.normcase(os.path.abspath(filename)) if not filename.startswith("<") else filename
        isLibrary = any(normalised.startswith(root) for root in roots)
        isProject = project is not None and normalised.startswith(project) and ".venv" not in normalised and "site-packages" not in normalised
        isApplication = isProject or (not isLibrary and not filename.startswith("<"))
        lineNumber = summary.lineno or 0
        code = []
        if isApplication and lineNumber:
            start = max(lineNumber - context, 1)
            for number in range(start, lineNumber + context + 1):
                text = linecache.getline(filename, number)
                if not text and number > lineNumber:
                    break
                code.append((number, text.rstrip("\n")))
        frames.append(Frame(_displayPath(filename, project), lineNumber, summary.name, code, isApplication))
    return frames


def _displayPath(filename: str, project: str | None) -> str:
    if project and os.path.normcase(os.path.abspath(filename)).startswith(project):
        return os.path.relpath(filename, project).replace("\\", "/")
    for marker in ("site-packages", "dist-packages"):
        if marker in filename:
            return filename.split(marker, 1)[1].lstrip("\\/").replace("\\", "/")
    return filename.replace("\\", "/")


# Rendering ------------------------------------------------------------------------------------------

_HIDDEN_HEADERS = {"cookie", "authorization", "proxy-authorization", "x-csrf-token", "x-xsrf-token", "x-api-key"}


def errorPayload(error: BaseException, request: Any = None) -> dict[str, Any]:
    solution = Solutions.find(error)
    frames = collectFrames(error)
    origin = next((frame for frame in reversed(frames) if frame.isApplication), frames[-1] if frames else None)
    payload: dict[str, Any] = {
        "message": str(error) or type(error).__name__,
        "exception": f"{type(error).__module__}.{type(error).__qualname__}",
        "file": origin.file if origin else None,
        "line": origin.line if origin else None,
        "trace": [{"file": frame.file, "line": frame.line, "function": frame.function, "application": frame.isApplication} for frame in frames],
    }
    if solution is not None:
        payload["solution"] = {"title": solution.title, "explanation": solution.explanation, "fix": solution.solution,
                               "command": solution.command, "docs": solution.docsUrl}
    return payload


def renderErrorPage(error: BaseException, request: Any = None) -> str:
    solution = Solutions.find(error)
    frames = collectFrames(error)
    origin = next((frame for frame in reversed(frames) if frame.isApplication), None)
    escape = html.escape
    parts: list[str] = []
    parts.append(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(type(error).__name__)}: {escape(_short(str(error)))}</title>
<style>{_STYLES}</style></head><body><main>
<header><p class="kind">{escape(type(error).__module__)}.<strong>{escape(type(error).__qualname__)}</strong></p>
<h1>{escape(str(error) or type(error).__name__)}</h1>""")
    if origin is not None:
        parts.append(f'<p class="where">in <code>{escape(origin.file)}</code> at line <strong>{origin.line}</strong>, inside <code>{escape(origin.function)}()</code></p>')
    if request is not None:
        method = getattr(request, "method", "")
        url = str(getattr(request, "url", "")) or getattr(request, "path", "")
        parts.append(f'<p class="request">{escape(str(method))} <code>{escape(url)}</code></p>')
    parts.append("</header>")
    if solution is not None:
        parts.append(f'<section class="solution"><h2>{escape(solution.title)}</h2><p>{escape(solution.explanation)}</p>'
                     f'<p class="fix"><strong>How to fix it:</strong> {escape(solution.solution)}</p>')
        if solution.command:
            parts.append(f'<pre class="command">{escape(solution.command)}</pre>')
        if solution.docsUrl:
            parts.append(f'<p><a href="{escape(solution.docsUrl)}">Read more in the docs</a></p>')
        parts.append("</section>")
    parts.append('<section class="stack"><h2>Stack</h2>')
    pendingLibrary: list[Frame] = []

    def flushLibrary() -> None:
        if not pendingLibrary:
            return
        label = f"{len(pendingLibrary)} framework frame{'s' if len(pendingLibrary) != 1 else ''}"
        items = "".join(f"<li><code>{escape(frame.file)}:{frame.line}</code> in {escape(frame.function)}()</li>" for frame in pendingLibrary)
        parts.append(f'<details class="library"><summary>{label}</summary><ul>{items}</ul></details>')
        pendingLibrary.clear()

    for frame in reversed(frames):
        if not frame.isApplication:
            pendingLibrary.append(frame)
            continue
        flushLibrary()
        lines = "".join(
            f'<span class="{"current" if number == frame.line else "line"}"><span class="number">{number}</span>{escape(text) or " "}</span>'
            for number, text in frame.code)
        parts.append(f'<article class="frame"><h3><code>{escape(frame.file)}</code> line {frame.line}, in {escape(frame.function)}()</h3>'
                     f'<pre>{lines}</pre></article>')
    flushLibrary()
    parts.append("</section>")
    if request is not None:
        headers = getattr(request, "headers", {}) or {}
        rows = "".join(f"<tr><th>{escape(str(key))}</th><td>{escape('(hidden)' if str(key).lower() in _HIDDEN_HEADERS else str(value))}</td></tr>"
                       for key, value in headers.items())
        parts.append(f'<section class="details"><h2>Request headers</h2><table>{rows}</table></section>')
    chain = error.__cause__ or (error.__context__ if not error.__suppress_context__ else None)
    if chain is not None:
        parts.append(f'<section class="details"><h2>Caused by</h2><p><code>{escape(type(chain).__name__)}</code>: {escape(str(chain))}</p></section>')
    parts.append('<footer>This page shows because APP_DEBUG is on. Turn it off in production: visitors then see a plain error page.</footer>'
                 "</main></body></html>")
    return "".join(parts)


def _short(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


_STYLES = """
*{box-sizing:border-box}body{margin:0;background:#f6f7fb;color:#1d2433;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 20px 64px}header{background:#fff;border:1px solid #e3e6ef;border-radius:12px;padding:24px 28px}
.kind{margin:0 0 6px;color:#6b7385;font-size:13px}h1{margin:0;font-size:24px;line-height:1.3;color:#b42318;word-break:break-word}
.where,.request{margin:10px 0 0;color:#4b5365}code{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:13px}
section{margin-top:20px}h2{font-size:16px;margin:0 0 10px}
.solution{background:#ecfdf3;border:1px solid #abefc6;border-radius:12px;padding:20px 28px}.solution h2{color:#067647}
.solution .fix{margin-bottom:0}.command{background:#0f172a;color:#e2e8f0;border-radius:8px;padding:10px 14px;margin:12px 0 0}
.frame{background:#fff;border:1px solid #e3e6ef;border-radius:12px;margin-bottom:12px;overflow:hidden}
.frame h3{margin:0;padding:10px 16px;font-size:13px;font-weight:600;background:#f9fafc;border-bottom:1px solid #e3e6ef}
.frame pre{margin:0;padding:8px 0;overflow-x:auto;font:13px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace}
.frame pre span.line,.frame pre span.current{display:block;padding:0 16px;white-space:pre}.frame pre span.current{background:#fef3f2;color:#912018}
.number{display:inline-block;width:42px;color:#98a2b3;user-select:none}
details.library{margin:0 0 12px;color:#6b7385}details.library summary{cursor:pointer;padding:6px 2px}details.library ul{margin:4px 0;padding-left:22px}
.details table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e3e6ef;border-radius:12px;overflow:hidden}
.details th,.details td{text-align:left;padding:6px 12px;border-bottom:1px solid #eef0f5;font-size:13px;vertical-align:top}.details th{width:220px;color:#4b5365}
footer{margin-top:28px;color:#6b7385;font-size:13px}
"""

__all__ = ["Frame", "Solution", "SolutionRegistry", "Solutions", "collectFrames", "errorPayload", "renderErrorPage"]

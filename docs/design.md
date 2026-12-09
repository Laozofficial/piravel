# Piravel design decisions

This file is the constitution. Every API proposal is checked against it. Decisions
here were made deliberately; reopen one with an issue, not a pull request.

## 1. Who Piravel is for

Someone who has never written Python. Their first Python is a Piravel project. The
secondary audience is Laravel developers, who should read a Piravel codebase on day one.
Experienced Python developers are welcome but are not the design target, and their
objections to magic, camelCase or `this` are expected and accepted.

The competitor is not Django or FastAPI. It is "learn JavaScript and use Next.js".

## 2. The one rule

When the Laravel way and the Pythonic way disagree, Piravel does it the Laravel way
unless Python makes it impossible. Ties go to Laravel. Always.

## 3. Pure Python, no dialect (Option A)

Piravel files are ordinary `.py` files run by CPython. There is no custom syntax, no
transpiler, no import hook rewriting source. Reason: a dialect loses every editor,
debugger, linter, formatter, type checker, tutorial and Stack Overflow answer. The only
compiled language in Piravel is the template language (section 10), exactly as Blade is
the only compiled language in Laravel.

Consequences that cannot be hidden and are taught on page one of the docs:

| Laravel | Piravel | Why |
|---|---|---|
| `$post->title` | `post.title` | no `$`, no arrow |
| `Post::find(1)` | `Post.find(1)` | same dot |
| `['a' => 1]` | `{'a': 1}` | dict |
| `fn($q) => $q->where()` | `lambda q: q.where()` | closure keyword |
| `{ }` and `;` | indentation | formatter runs on save |
| `null` / `true` / `false` | `None` / `True` / `False` | |
| `public function name()` | `def name(this):` | the one new rule |

## 4. Naming

- Public API is camelCase: `findOrFail`, `orderBy`, `apiResource`, `whereHas`,
  `createToken`. pep8-naming is turned off in the linter on purpose.
- Methods take `this`, never `self`, in framework code, generated code and docs.
  Python does not care what the first parameter is called; Laravel developers do.
- Reserved-word collisions get a trailing underscore plus a readable alias:
  `with_()` (alias `load()`), `exclude()` for Laravel's `except()`.
- `throw(X(...))` helper exists so beginners never meet `raise`.
- Visibility: `@public`, `@protected`, `@private` decorators are documentation only.
  Nothing is enforced. `_name` is the real "do not call from outside" signal.
  There is no `public class`; Laravel classes are always public too.

## 5. Declarative where Python would be verbose

`def` and `this` appear only where a function genuinely exists: controller actions,
policies, form requests, alter-migrations. Everything else is a declaration.

Model:

```python
class Post(Model, SoftDeletes):
    fillable = ['title', 'body', 'published']
    casts = {'published': 'bool', 'published_at': 'datetime'}

    author   = BelongsTo(User)
    comments = HasMany(Comment)
    tags     = BelongsToMany(Tag).withTimestamps()

    published = Scope(lambda q: q.where('published', True))
```

Create-migration:

```python
class CreatePostsTable(Migration):
    create = 'posts'
    columns = [
        id(),
        string('title'),
        text('body'),
        boolean('published').default(False),
        foreignId('user_id').constrained().cascadeOnDelete(),
        timestamps(),
    ]
```

`down()` is derived. Alter-migrations use `def up(this)` with `with Schema.table('posts') as table:`.
The method form (`def author(this): return this.belongsTo(User)`) also works for people who
prefer it; generators emit the declarative form.

## 6. `ctx`: the framework behind one word

Controller actions receive what they need by type hint. All injectable types live in one
namespace so autocomplete on `ctx.` is the tour of the framework and one import line
(written by the generator) covers everything.

```python
from piravel import ctx

def update(this, request: ctx.Request, gate: ctx.Gate, post: Post):
    gate.authorize('update', post)
    post.update(request.validate({'title': 'sometimes|string|max:255'}))
    return PostResource(post)
```

Three ways in, one mechanism, all supported:

```python
def store(this, c: ctx.Context):             # the whole bag
def store(this, request: ctx.Request):       # a slice (what tutorials teach)
def store(this, request: StorePostRequest):  # a FormRequest, validates before entry
```

`Post` as a type hint is route-model binding and 404s when missing.

Naming rule: `ctx` is the namespace. The full object is `Context`, parameter name `c`
or `context` in generated code. Two things called `ctx` in one file is forbidden.

Code that is not a controller does not thread `ctx` through every signature (the Koa
and Gin failure mode). It calls `context()`, backed by contextvars, safe under threads
and async. Outside a request `context()` returns a Context whose `request` is `None`.

`ctx` method names are Laravel's: `validate`, `authorize`, `user`, `redirect().route()`,
`back()`, `with_()`, `input`, `query`, `file`, `header`, `json`, `noContent`.

## 7. Routing

Laravel's `Route` facade. Groups use a `with` block because a Python lambda cannot hold
statements; this is the only structural difference in a routes file.

```python
Route.get('/posts', [PostController, 'index'])
Route.apiResource('posts', PostController).only(['store', 'update', 'destroy'])

with Route.middleware('auth:token').prefix('admin').group():
    Route.apiResource('users', UserController)
```

`routes/api.py` is prefixed `/api` and gets the `api` middleware group automatically.

## 8. Sync by default, async opt-in

Beginners never see `async` or `await`. Actions are synchronous and run on a thread
pool over an ASGI server. Async is opt-in per route for people who outgrow sync. The
relationship-loading syntax (`post.author`, no await) is fixed by this decision and is
why async cannot be the default.

## 9. One obvious way

One ORM, one template engine, one CLI, one first-party frontend stack, one or two
deploy targets. Docs never mention alternatives. Virtual environments, pip, ASGI
servers and imports of the user's own classes are handled by the CLI or hidden.

```
pip install piravel
piravel new blog
cd blog
piravel serve
```

The user never types `python`, `venv`, `pip install` or `uvicorn` again.

## 10. Templates are Blade

HTML plus `@if`, `@foreach`, `{{ }}`, `@extends`, `@section`, components with slots,
compiled to Python. Variables keep the `$` so existing Blade templates and tutorials
paste in unchanged. `{{ $post.author.name }}` rather than `->`.

## 11. Generators write the first version of everything

No beginner faces an empty file. Every `make:` command emits complete, working,
commented code with the imports already written, `@public` on every method, and
example relationships or rules commented out. `make:model Post --all` yields model,
migration, controller, requests, resource and policy, wired.

## 12. Errors teach

Every framework exception carries a one-paragraph plain-English explanation and a docs
link. Framework frames are collapsed in tracebacks; the user's own code is shown.
The fifty most common beginner mistakes get a specific suggested fix.

## 13. Build order

1. CLI and project generator (the first ten minutes decide whether anyone stays)
2. Model layer with auto-migrations (the daily experience)
3. Router, controllers, ctx injection, templates: enough for a CRUD app
4. Error page and tinker REPL (the teachers)
5. Auth scaffolding and token auth
6. Validation rule set (about 80 rules), policies, resources, form requests
7. Queues, events, scheduler, mail, notifications, cache, storage
8. Everything else

Mail, and everything after it, lives in the framework itself (`piravel.mail`, `piravel.queue`,
`piravel.cache` and the rest), not in a separate repository: the split into packages stops at the
layers Laravel itself ships as reusable libraries (console, ORM, templates, auth, validation).

As of December 2026 steps 1 to 7 of this order exist, and step 8 has begun with the HTTP client,
factories, localisation, the string, array and date helpers, and API resources. Every change
lands through a pull request that runs the test suite on Python 3.11, 3.12 and 3.13.

Ship a tutorial that builds a blog in under an hour before any advanced feature. If a
person with no Python experience cannot complete it, nothing else matters yet.

## 14. Foundations under the hood

Build on, never expose: Starlette for ASGI and HTTP primitives. The CLI
(piravel-console) and the ORM (SnakeORM) are Piravel's own packages, in their own
repositories. An app imports each package by its own name (`from snakeorm import Model`),
never through `piravel`, so the ORM can be swapped out (section 16).

SnakeORM talks to the DB-API drivers directly (sqlite3, PyMySQL, psycopg) through its own
query and schema grammars, one per database, the way Eloquent sits on PDO. SQLAlchemy was
considered and rejected: its own naming and semantics would leak through error messages
and edge cases, and `toSql()` must show exactly the SQL that runs.

Original effort goes to the three things nobody has done well in Python: Eloquent with
relationships and eager loading, a Blade compiler with components and slots, and the
generator experience.

## 15. Prior art and why it did not win

Masonite is the closest existing attempt and never reached critical mass. Orator was a
near-direct Eloquent port and is abandoned. Study both. The lesson is maintenance load
and the lack of a beginner-first story, not that the idea is wrong. Rails taught a
generation Ruby; Piravel's job is to do that for Python.

## 16. The ORM is swappable; Blade is not

Piravel ships SnakeORM as its ORM, and it is a default, not a requirement. Someone who prefers
SQLAlchemy or another ORM must be able to use it without forking the framework or carrying
SnakeORM along unused.

Blade is different. It is the one template engine, a hard dependency of the core, and there is
no contract for other engines. Supporting several would cost far more than it gives a beginner,
so it waits until there is a real need (decided 2026-12-09).

The rules that make this true:

- The core never imports a package it does not need to start. `pip install piravel` runs a
  web app with routes, controllers, middleware, sessions, cache, queues and mail with no ORM
  installed.
- Where the framework needs something from a package, it names a small contract and asks for
  whatever was registered for it. The package's bridge registers it. Nothing in the core
  checks `isinstance(x, snakeorm.Model)`.
- A package owns everything that is only meaningful with it, as Laravel's components do.
  `illuminate/database` holds Eloquent, the query builder, migrations, seeders, factories, the
  `migrate` commands and `DatabaseServiceProvider`. So SnakeORM holds its models, migrations,
  seeders, factories, its `migrate` and `db:seed` commands, and the
  `snakeorm.piravel.DatabaseServiceProvider` that connects it to a Piravel app.
- The generators stay in the core and write SnakeORM code. The ones that touch the ORM
  (`make:model`, `make:migration`, `make:seeder`, `make:factory`, `make:auth`, `install:api`,
  `passport:install`, `passport:client`, and the `session:table`, `cache:table`, `queue:table`,
  `queue:failed-table` and `notifications:table` migrations) refuse to run, and say why, when
  SnakeORM is not installed or the app turned it off with `dontDiscover`. The rest
  (`make:controller`, `make:request`, `make:view`, ...) run with any ORM. Generators for other
  ORMs and migration tools come later.
- A bridge is a service provider. A package offers it through the `piravel.providers` entry
  point and Piravel loads it before the app's own, as Laravel's package discovery does; an app
  turns one off with `dontDiscover = ['snakeorm']` in `bootstrap/providers.py`, or lists a
  provider of its own there. A third-party bridge works the same way and gets no special treatment.
- `piravel new` lists SnakeORM as the app's own dependency next to Piravel
  (`dependencies = ["piravel", "snakeorm"]`, or `snakeorm[mysql]` and so on for the database
  picked), so a beginner still gets a complete Laravel-shaped app on day one.

The database contracts, in `piravel.contracts.database`:

- **Connections.** Framework services that store rows (the database cache store, session
  driver, queue and failed-job tables, database notifications, password resets, the `exists`
  and `unique` rules) ask `piravel.database.Database.connection(name)` for a connection with
  Laravel's query builder shape: `table(name)` returning a builder with `where`, `first`,
  `get`, `insert`, `update`, `delete`, `increment` and `transaction`. A bridge registers the
  resolver. Without one, those drivers explain which bridge to install, and the file, array and
  redis drivers keep working.
- **Raw SQL.** `from piravel import DB` (`select`, `selectOne`, `scalar`, `insert`,
  `insertGetId`, `update`, `delete`, `statement`, `unprepared`, `transaction`) works with no ORM:
  the core opens the connections in `config/database.py` itself over the DB-API drivers, with `?`
  placeholders everywhere. When an ORM registered a resolver, `DB` forwards to the ORM's
  connection instead, so there is only ever one connection. The core has no query builder;
  `DB.table()` needs an ORM.
- **Route binding.** `def show(this, post: Post)` binds when `Post` has a
  `resolveRouteBinding(value, field=None)` class method, Laravel's own name. `None` becomes a
  404. Any ORM qualifies by adding that one method.
- **Not found.** A bridge registers its "record not found" exception with
  `NotFound.register(ModelNotFound)`, and the framework turns it into a 404 page or JSON.
- **Testing.** `RefreshDatabase` points the app at an in-memory SQLite database through
  `DB_CONNECTION` and `DB_DATABASE`, then asks the registered refresher
  (`Database.refreshUsing`) to run the migrations and seed. SnakeORM's bridge registers one.
- **Notifications.** `Notifiable.notifications()` queries the model registered with
  `useDatabaseNotificationModel()`. SnakeORM's bridge registers its `DatabaseNotification`.
- **Tinker.** A provider's `tinkerNames()` adds names to the `piravel tinker` prompt; SnakeORM's
  adds `DB`, `Schema`, `Model` and the rest.

Sanctum and Passport store tokens through SnakeORM models, as Laravel's do through Eloquent, so
piravel-auth loads them on first use and the rest of auth needs no ORM.

Today SnakeORM is behind these contracts. Next come generators for other ORMs and migration
tools; auth's user providers and token storage, and validation, may follow.


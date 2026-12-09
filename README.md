# Piravel

Laravel for people who have never written Python.

Piravel is an open-source Python web framework whose entire surface is modelled on
Laravel: the same method names, the same validation rule strings, the same `make:`
commands, the same Blade-style templates, the same resource controllers. If you know
Laravel, you can read a Piravel project on day one. If you know neither, Piravel is
designed to be the first Python you ever write.

> Status: pre-alpha. The design is settled; the code is just getting started.
> See [docs/design.md](docs/design.md) for the decisions that shape everything.

## The idea in one file

```python
from piravel import Controller, ctx
from app.models import Post
from app.resources import PostResource

class PostController(Controller):
    def index(this, request: ctx.Request):
        posts = Post.published().with_('author').latest().paginate(15)
        return PostResource.collection(posts)

    def update(this, request: ctx.Request, gate: ctx.Gate, post: Post):
        gate.authorize('update', post)
        post.update(request.validate({
            'title': 'sometimes|string|max:255',
            'body': 'sometimes|string',
        }))
        return PostResource(post)
```

A Laravel developer relearns exactly one rule: `public function name()` becomes
`def name(this):`. Everything else is the Laravel they already know.

## What makes it different

- **One obvious way.** One ORM, one template engine, one CLI. No choices to make.
- **Generators write the first version of everything.** `piravel make:model Post --all`
  produces a model, migration, controller, requests, resource and policy that already work.
- **Declarative where Python would be verbose.** Models and create-migrations have no
  `def` and no `this`. Relationships, scopes and columns are declarations.
- **`ctx` is the whole framework behind one word.** Type-hint `ctx.Request`, `ctx.Auth`,
  `ctx.Session`, `ctx.Cache` and it is injected. Autocomplete on `ctx.` is the tour.
- **The Python that scares people is hidden.** Virtual environments, pip, ASGI servers,
  imports of your own classes, async: handled by the CLI or made optional.
- **Errors teach.** Every framework exception explains itself and links to the fix.

## Quick start

```
pip install piravel
piravel new blog
cd blog
piravel serve
```

`piravel new` asks which database the app will use (SQLite, MySQL, MariaDB or PostgreSQL),
writes the matching `.env`, and installs the driver for it along with the framework.
Pass `--database=mysql` to skip the question. SQLite needs nothing extra. On an existing
install, the driver comes from an extra:

```
pip install piravel[mysql]      # or piravel[mariadb], piravel[pgsql], piravel[all]
```

Until the first PyPI release, install the packages from GitHub:

```
pip install "git+https://github.com/Laozofficial/piravel-console" "git+https://github.com/Laozofficial/snakeorm" "git+https://github.com/Laozofficial/piravel-blade" "git+https://github.com/Laozofficial/piravel-auth" "git+https://github.com/Laozofficial/piravel-validation" "git+https://github.com/Laozofficial/piravel"
```

## What works today

```
piravel new blog            # project skeleton, virtual environment, git init
cd blog
piravel make:model Post --all
piravel route:list
piravel serve               # http://127.0.0.1:8000, reloads on change
```

- Routing: `Route.get/post/put/patch/delete/any/match`, `resource`, `apiResource` with
  `only` and `exclude`, groups via `with Route.prefix().middleware().group():`, named routes.
- Controllers with `ctx` injection: `request: ctx.Request`, `c: ctx.Context`, route params by name.
- Responses: return a dict for JSON, a string for HTML, `response().json()`, `redirect().route()`.
- Generators: `make:model`, `make:controller` (`--api`, `--resource`, `--model`), `make:migration`,
  `make:request`, `make:resource`, `make:policy`, `make:middleware`, `make:command`, `make:view`.
- Blade, from [piravel-blade](https://github.com/Laozofficial/piravel-blade): `@extends`,
  `@section`, `@include`, `@foreach` with `$loop`, `<x-component>` tags with slots and
  `@props`, `@push`/`@stack`, custom `Blade.directive()`; errors name the view and line;
  `make:component`, `view:clear`, `view:cache`.
- The database layer, from [SnakeORM](https://github.com/Laozofficial/snakeorm): `Model` with
  fillable, casts, scopes, accessors, soft deletes and events; `HasOne`, `HasMany`, `BelongsTo`,
  `BelongsToMany` with eager loading; `DB`, `Schema`, declarative migrations; route model
  binding (`def show(this, post: Post)` loads the Post or answers 404); `migrate`,
  `migrate:rollback`, `migrate:reset`, `migrate:refresh`, `migrate:fresh`, `migrate:status`,
  `db:seed`, `make:seeder`.

- Sessions and cookies: file, cookie, database and array drivers, flash data, `old()`, CSRF
  protection in the `web` group (`@csrf`, `X-CSRF-TOKEN`, 419 on a mismatch, skipped when
  `APP_ENV=testing`), a middleware pipeline with groups and aliases, `abort()`.
- Authentication, from [piravel-auth](https://github.com/Laozofficial/piravel-auth): `Auth.attempt`,
  `Auth.user`, remember-me, `Hash`, `Gate` and policies, password resets, the `auth`, `guest`,
  `verified`, `can`, `ability` and `scope` middleware; guard drivers for sessions, API tokens
  (Sanctum: `createToken`, abilities), JWT (HS and RS, blacklists, JWKS), an OAuth2 server
  (Passport: authorization code with PKCE, client credentials, password and refresh grants,
  scopes, `Passport.routes()`), social login (Socialite: GitHub, Google, Facebook, GitLab,
  Discord, Microsoft, LinkedIn, X, Bitbucket, Slack, Apple, any OpenID Connect issuer), and
  hosted identity providers (WorkOS, Auth0, Clerk, Firebase, Supabase, Okta, Keycloak,
  Cognito). `make:auth` scaffolds login, registration and password reset with views;
  `install:api`, `passport:install`, `passport:client`, `key:generate`, `session:table`.

- Validation, from [piravel-validation](https://github.com/Laozofficial/piravel-validation):
  `request.validate({'title': 'required|string|max:255'})` with every Laravel rule, nested and
  wildcard fields, `Rule.in_`, `Rule.unique('users').ignore(user)`, `Password.min(8).mixedCase()`,
  custom rule classes and closures, `make:request` form requests validated before the action
  runs, `$errors` and `@error` in Blade, `old()`; invalid input answers 422 JSON to API clients
  and redirects back with the errors and old input otherwise; multipart uploads as
  `request.file('avatar')` with `image`, `mimes` and `dimensions` rules.

- Mail, in the core: `Mail.to(user).send(OrderShipped(order))` with mailables built from
  `Envelope`, `Content` and `Attachment` (or the classic `build()` chain), every public attribute
  of the mailable a variable in its view, Markdown mail with `<x-mail::message>`, `<x-mail::button>`,
  `<x-mail::panel>`, `<x-mail::table>` and `<x-mail::subcopy>` rendered as HTML with the theme's CSS
  inlined plus a plain text version, embedded images, tags and metadata, `Mail.send(view, data,
  callback)`, `Mail.raw`, `Mail.html`, `alwaysFrom`/`alwaysTo`; transports smtp, sendmail, log,
  array, failover, roundrobin, Amazon SES, Mailgun, Postmark and Resend, and your own engine
  through `Mail.extend('name', lambda config: MyTransport(config))`; `Mail.fake()` with
  `assertSent`, `assertQueued`, `assertNothingSent` and the mailable's own `assertSeeInHtml`,
  `assertHasTo`; `make:mail --markdown`, `mail:publish`. (Queues are not here yet, so `queue()`
  sends right away.)

Not yet: factories, queues, events, notifications.

## Project layout

`piravel new` produces Laravel's folder structure file for file, with `.py` where Laravel
has `.php`: `app/Http/Controllers`, `app/Http/Middleware`, `app/Http/Requests`,
`app/Http/Resources`, `app/Models`, `app/Policies`, `app/Providers`, `app/Console/Commands`,
`bootstrap/app.py` and `bootstrap/providers.py`, `config/*.py` (each defines a dict named
`config`), `database/{migrations,seeders,factories}`, `public/index.py` (the HTTP entry point),
`resources/{views,css,js}`, `routes/{web,api,console}.py`, `storage/{app,framework,logs}`,
`tests/{Feature,Unit}`. Every class is re-exported from its folder, so
`from app.Models import Post` works without import bookkeeping.

## Repositories

Piravel is split the way Laravel is, one repository per layer. The framework depends on
the libraries; none of them depends on the framework.

| Repository | What it owns |
|---|---|
| [piravel](https://github.com/Laozofficial/piravel) | the framework: routing, `ctx`, controllers, templates, sessions, mail, and its own commands |
| [piravel-console](https://github.com/Laozofficial/piravel-console) | the command framework and the `piravel` executable, including `piravel new` |
| [snakeorm](https://github.com/Laozofficial/snakeorm) | SnakeORM: the Eloquent layer, query builder, schema builder, migrations |
| [piravel-blade](https://github.com/Laozofficial/piravel-blade) | the Blade compiler and renderer |
| [piravel-auth](https://github.com/Laozofficial/piravel-auth) | every way an app logs people in: sessions, tokens, JWT, OAuth2, social login, hosted providers |
| [piravel-validation](https://github.com/Laozofficial/piravel-validation) | Laravel's validator: the rules, Rule and Password builders, MessageBag, file rules |

Packages add commands by declaring them in the `piravel.commands` entry point group.

## Contributing

Piravel is MIT licensed, the same license Laravel uses. See
[CONTRIBUTING.md](CONTRIBUTING.md). Read `docs/design.md` before proposing an API:
familiarity with Laravel beats Python idiom in every tie-break.

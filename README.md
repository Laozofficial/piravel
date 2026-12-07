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

## Quick start (target experience)

```
pip install piravel
piravel new blog
cd blog
piravel serve
```

## Repositories

Piravel is split the way Laravel is, one repository per layer. The framework depends on
the libraries; none of them depends on the framework.

| Repository | What it owns |
|---|---|
| [piravel](https://github.com/Laozofficial/piravel) | the framework: routing, `ctx`, controllers, templates, and its own commands |
| [piravel-console](https://github.com/Laozofficial/piravel-console) | the command framework and the `piravel` executable, including `piravel new` |
| piravel-orm (planned) | the Eloquent layer, query builder, schema builder, migrations |
| piravel-blade (planned) | the template compiler |

Packages add commands by declaring them in the `piravel.commands` entry point group.

## Contributing

Piravel is MIT licensed, the same license Laravel uses. See
[CONTRIBUTING.md](CONTRIBUTING.md). Read `docs/design.md` before proposing an API:
familiarity with Laravel beats Python idiom in every tie-break.

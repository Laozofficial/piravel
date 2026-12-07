# Contributing to Piravel

## The one rule

When a Laravel way and a Pythonic way disagree, Piravel does it the Laravel way,
unless Python makes it impossible. The target user has never written Python and
should never have to notice they are.

## Naming

- Public API is camelCase: `findOrFail`, `orderBy`, `apiResource`, `whereHas`.
- Methods take `this`, not `self`, in all framework and generated code.
- Reserved-word collisions get a trailing underscore or a documented alias:
  `with_()` (alias `load()`), `exclude()` for Laravel's `except()`.
- No em dashes anywhere: code, comments, docs, commit messages.

## Before you open a pull request

- `pytest` passes.
- New public methods have a one-line docstring and a docs entry.
- Any new user-facing exception carries a plain-English message and a docs link.

## Development

```
git clone https://github.com/Laozofficial/piravel
cd piravel
pip install -e ".[dev]"
pytest
```

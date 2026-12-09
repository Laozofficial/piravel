"""The small objects behind the ctx types that have no facade of their own:
ctx.Params, ctx.Files, ctx.View and ctx.Validator. ctx.Url is venom.routing.url_generator."""

from __future__ import annotations

from typing import Any


class RouteParams:
    """The route's parameters, by name: params.get('post'), params['post'], params.integer('page')."""

    def __init__(this, values: dict[str, Any]) -> None:
        this._values = dict(values)

    def get(this, key: str, default: Any = None) -> Any:
        return this._values.get(key, default)

    def all(this) -> dict[str, Any]:
        return dict(this._values)

    def has(this, key: str) -> bool:
        return key in this._values

    def integer(this, key: str, default: int = 0) -> int:
        try:
            return int(this._values[key])
        except (KeyError, TypeError, ValueError):
            return default

    def keys(this) -> list[str]:
        return list(this._values)

    def __getitem__(this, key: str) -> Any:
        return this._values[key]

    def __contains__(this, key: str) -> bool:
        return key in this._values

    def __iter__(this):
        return iter(this._values)

    def __len__(this) -> int:
        return len(this._values)

    def __repr__(this) -> str:
        return f"RouteParams({this._values!r})"


class UploadedFiles:
    """The request's uploaded files: files.get('avatar'), files.has('avatar'), files.all()."""

    def __init__(this, request: Any) -> None:
        this._request = request

    def get(this, key: str, default: Any = None) -> Any:
        return this._request.file(key, default)

    def has(this, key: str) -> bool:
        return this._request.hasFile(key)

    def all(this) -> dict[str, Any]:
        return this._request.allFiles()

    def __getitem__(this, key: str) -> Any:
        found = this._request.file(key)
        if found is None:
            raise KeyError(key)
        return found

    def __contains__(this, key: str) -> bool:
        return this._request.hasFile(key)

    def __iter__(this):
        return iter(this._request.allFiles())

    def __len__(this) -> int:
        return len(this._request.allFiles())


class ViewFactory:
    """Laravel's View facade: views.make('posts.show', {...}), views.exists('emails.welcome'), views.share(...)."""

    def make(this, name: str, data: dict[str, Any] | None = None) -> Any:
        from venom.view import view

        return view(name, data)

    def first(this, names: list[str], data: dict[str, Any] | None = None) -> Any:
        """The first of the views that exists: views.first(['custom.admin', 'admin'])."""
        for name in names:
            if this.exists(name):
                return this.make(name, data)
        raise LookupError(f"None of the views {names} exist.")

    def exists(this, name: str) -> bool:
        from venom.view import viewExists

        return viewExists(name)

    def share(this, key: str | dict[str, Any], value: Any = None) -> None:
        """Data every view receives."""
        from venom.view import Fang

        Fang.share(key, value)


class ValidatorFactory:
    """Laravel's Validator facade: validators.make(data, rules) to run yourself, or validate() to raise."""

    def make(this, data: dict[str, Any] | None = None, rules: dict[str, Any] | None = None,
             messages: dict[str, str] | None = None, attributes: dict[str, str] | None = None) -> Any:
        from venom.validation import validator

        return validator(data, rules, messages, attributes)

    def validate(this, data: dict[str, Any], rules: dict[str, Any], messages: dict[str, str] | None = None,
                 attributes: dict[str, str] | None = None) -> dict[str, Any]:
        """The validated data, or a ValidationException that answers 422 or redirects back with errors."""
        return this.make(data, rules, messages, attributes).validate()

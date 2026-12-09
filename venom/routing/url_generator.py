"""The URL generator: what `ctx.Url` hands an action, and what Laravel's `url()` returns with no
arguments. `url()` itself keeps returning the base URL as a string, so code written for 0.0.1
still works.

    def show(this, urls: ctx.Url):
        urls.to('/posts')          # 'https://example.com/posts'
        urls.route('posts.show', {'post': 1})
        urls.current()             # 'https://example.com/posts/1', without the query string
        urls.previous('/')         # the last page this visitor saw, or the fallback
"""

from __future__ import annotations

from typing import Any


class UrlGenerator:
    def to(this, path: str = "") -> str:
        """An absolute URL for a path, built from APP_URL."""
        from venom.support.helpers import url

        return url(path)

    def route(this, name: str, params: dict | Any = None) -> str:
        """The URL of a named route."""
        from venom.support.helpers import route

        return route(name, params)

    def asset(this, path: str) -> str:
        """The URL of a file in public/: ASSET_URL when set (a CDN), else APP_URL."""
        from venom.support.helpers import asset

        return asset(path)

    def current(this) -> str:
        """The current URL without its query string, as the visitor sent it."""
        request = this._request()
        return request.root() + request.url() if request is not None else this.to()

    def full(this) -> str:
        """The current URL with its query string."""
        request = this._request()
        return request.root() + request.fullUrl() if request is not None else this.to()

    def previous(this, fallback: str | None = None) -> str:
        """The last page this visitor saw with GET (web routes remember it), or the fallback."""
        from venom.foundation.context import context

        session = context().get("session")
        previousUrl = session.previousUrl() if session is not None else None
        if previousUrl:
            return previousUrl
        request = this._request()
        referer = request.header("referer") if request is not None else None
        if referer:
            return referer
        return this.to(fallback) if fallback is not None else this.to()

    def root(this) -> str:
        """The scheme and host the request came in on, or APP_URL outside a request."""
        request = this._request()
        return request.root() if request is not None else this.to()

    @staticmethod
    def _request() -> Any:
        from venom.foundation.context import context

        return context().request

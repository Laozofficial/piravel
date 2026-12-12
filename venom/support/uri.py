"""Uri: read a URL and build a changed copy of it.

    uri = Uri.of('https://example.com/posts?page=2#top')
    uri.scheme()                 # 'https'
    uri.host()                   # 'example.com'
    uri.path()                   # 'posts'
    uri.query().get('page')      # '2'
    uri.fragment()               # 'top'

    Uri.of('https://example.com').withPath('/users').withQuery({'page': 2}).value()
    # 'https://example.com/users?page=2'

    Uri.to('/dashboard')                         # built from APP_URL
    Uri.route('posts.show', {'post': 1})
    Uri.signedRoute('unsubscribe', {'user': 1})

A Uri never changes: every with... method returns a new one.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit


class UriQueryString:
    """The query string of a Uri, read as a dict. A name that ends in [] collects a list."""

    def __init__(this, query: str = "") -> None:
        this._query = query or ""

    def all(this, *keys: str) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for name, value in parse_qsl(this._query, keep_blank_values=True):
            if name.endswith("[]"):
                values.setdefault(name[:-2], []).append(value)
            elif name in values:
                existing = values[name]
                values[name] = existing + [value] if isinstance(existing, list) else [existing, value]
            else:
                values[name] = value
        if keys:
            return {key: values.get(key) for key in keys}
        return values

    def get(this, key: str, default: Any = None) -> Any:
        return this.all().get(key, default)

    def has(this, *keys: str) -> bool:
        values = this.all()
        return all(key in values for key in keys)

    def missing(this, *keys: str) -> bool:
        return not this.has(*keys)

    def toArray(this) -> dict[str, Any]:
        return this.all()

    def value(this) -> str:
        return this._query

    def decode(this) -> str:
        from urllib.parse import unquote

        return unquote(this._query)

    def isEmpty(this) -> bool:
        return this._query == ""

    def __str__(this) -> str:
        return this._query

    def __bool__(this) -> bool:
        return this._query != ""


class Uri:
    def __init__(this, uri: Any = "") -> None:
        text = "" if uri is None else str(uri)
        parts = urlsplit(text)
        this._scheme = parts.scheme
        this._user = parts.username
        this._password = parts.password
        this._host = parts.hostname or ""
        try:
            this._port = parts.port
        except ValueError:
            this._port = None
        this._path = parts.path
        this._query = parts.query
        this._fragment = parts.fragment

    # Making one -----------------------------------------------------------------------------------

    @classmethod
    def of(cls, uri: Any = "") -> "Uri":
        return uri if isinstance(uri, Uri) else cls(uri)

    @classmethod
    def to(cls, path: str = "") -> "Uri":
        """A Uri for a path of this application, built from APP_URL."""
        from venom.support.helpers import url

        return cls(str(url(path)))

    @classmethod
    def route(cls, name: str, parameters: dict | Any = None) -> "Uri":
        from venom.support.helpers import route

        return cls(route(name, parameters))

    @classmethod
    def signedRoute(cls, name: str, parameters: dict | Any = None, expiration: Any = None) -> "Uri":
        from venom.routing.url_generator import UrlGenerator

        return cls(UrlGenerator().signedRoute(name, parameters, expiration))

    @classmethod
    def temporarySignedRoute(cls, name: str, expiration: Any, parameters: dict | Any = None) -> "Uri":
        from venom.routing.url_generator import UrlGenerator

        return cls(UrlGenerator().temporarySignedRoute(name, expiration, parameters))

    # Reading --------------------------------------------------------------------------------------

    def scheme(this) -> str | None:
        return this._scheme or None

    def user(this, withPassword: bool = False) -> str | None:
        if this._user is None:
            return None
        if withPassword and this._password is not None:
            return f"{this._user}:{this._password}"
        return this._user

    def password(this) -> str | None:
        return this._password

    def host(this) -> str | None:
        return this._host or None

    def port(this) -> int | None:
        return this._port

    def path(this) -> str:
        """The path without its leading slash; '/' for the root."""
        trimmed = this._path.strip("/")
        return trimmed if trimmed else "/"

    def pathSegments(this) -> Any:
        from venom.support.collection import Collection

        return Collection([segment for segment in this._path.split("/") if segment != ""])

    def query(this) -> UriQueryString:
        return UriQueryString(this._query)

    def fragment(this) -> str | None:
        return this._fragment or None

    def authority(this) -> str:
        """user:password@host:port, the part between the scheme and the path."""
        authority = this._host
        if ":" in authority:
            authority = f"[{authority}]"       # an IPv6 address
        if this._user is not None:
            credentials = quote(this._user, safe="")
            if this._password is not None:
                credentials += ":" + quote(this._password, safe="")
            authority = f"{credentials}@{authority}"
        if this._port is not None:
            authority += f":{this._port}"
        return authority

    def isEmpty(this) -> bool:
        return this.value() == ""

    # Changing (each returns a new Uri) ------------------------------------------------------------

    def _copy(this, **changes: Any) -> "Uri":
        copy = Uri.__new__(Uri)
        copy.__dict__.update(this.__dict__)
        for name, value in changes.items():
            setattr(copy, "_" + name, value)
        return copy

    def withScheme(this, scheme: str) -> "Uri":
        return this._copy(scheme=str(scheme).rstrip(":/"))

    def withUser(this, user: str | None, password: str | None = None) -> "Uri":
        return this._copy(user=user, password=password if user is not None else None)

    def withHost(this, host: str) -> "Uri":
        return this._copy(host=host)

    def withPort(this, port: int | None) -> "Uri":
        return this._copy(port=int(port) if port is not None else None)

    def withPath(this, path: str) -> "Uri":
        return this._copy(path="/" + str(path).lstrip("/") if path else "")

    def withQuery(this, query: dict[str, Any], merge: bool = True) -> "Uri":
        """Add query values, replacing any of the same name. None removes a name."""
        values = this.query().all() if merge else {}
        for name, value in query.items():
            if value is None:
                values.pop(name, None)
            else:
                values[name] = value
        return this._copy(query=_buildQuery(values))

    def withQueryIfMissing(this, query: dict[str, Any]) -> "Uri":
        existing = this.query().all()
        return this.withQuery({name: value for name, value in query.items() if name not in existing})

    def pushOntoQuery(this, key: str, values: Any) -> "Uri":
        """Add to a list in the query: pushOntoQuery('tags', ['new'])."""
        existing = this.query().all()
        current = existing.get(key, [])
        current = current if isinstance(current, list) else [current]
        additions = list(values) if isinstance(values, (list, tuple, set)) else [values]
        existing[key] = current + additions
        return this._copy(query=_buildQuery(existing))

    def replaceQuery(this, query: dict[str, Any]) -> "Uri":
        return this.withQuery(query, merge=False)

    def withoutQuery(this, keys: Any = None) -> "Uri":
        """Drop the named query values, or the whole query string when no name is given."""
        if keys is None:
            return this._copy(query="")
        unwanted = {keys} if isinstance(keys, str) else set(keys)
        return this._copy(query=_buildQuery({name: value for name, value in this.query().all().items()
                                             if name not in unwanted}))

    def withFragment(this, fragment: str | None) -> "Uri":
        return this._copy(fragment=str(fragment).lstrip("#") if fragment else "")

    # Output ---------------------------------------------------------------------------------------

    def value(this) -> str:
        return urlunsplit((this._scheme, this.authority(), this._path, this._query, this._fragment))

    def decode(this) -> str:
        from urllib.parse import unquote

        return unquote(this.value())

    def redirect(this, status: int = 302) -> Any:
        """A redirect response to this Uri."""
        from venom.http.response import redirect

        return redirect(this.value(), status)

    def __str__(this) -> str:
        return this.value()

    def __repr__(this) -> str:
        return f"Uri({this.value()!r})"

    def __eq__(this, other: object) -> bool:
        return isinstance(other, (Uri, str)) and str(other) == this.value()

    def __hash__(this) -> int:
        return hash(this.value())


def _buildQuery(values: dict[str, Any]) -> str:
    pairs: list[tuple[str, str]] = []
    for name, value in values.items():
        if isinstance(value, (list, tuple, set)):
            pairs.extend((f"{name}[]", _queryText(item)) for item in value)
        else:
            pairs.append((name, _queryText(value)))
    return urlencode(pairs)


def _queryText(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)

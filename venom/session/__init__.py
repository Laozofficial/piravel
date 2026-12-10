"""Sessions, Laravel's way.

    session: ctx.Session

    session.put('cart', items)
    session.get('cart', [])
    session.flash('status', 'Saved!')      # for the next request only
    session.regenerate()
    session.token()                         # the CSRF token

Drivers (config/session.py): `file` (storage/framework/sessions), `cookie` (signed, in the
browser), `database` (a `sessions` table), `redis` (the `connection` named in config/database.py
under `redis`, with Venom's own client: nothing to install), `array` (tests and queue jobs). The StartSession
middleware in the `web` group loads the session before the route runs and saves it after.
"""

from venom.session.store import (ArraySessionStore, CookieSessionStore, DatabaseSessionStore, FileSessionStore, RedisSessionStore, Session,
                                 SessionManager)

__all__ = ["Session", "SessionManager", "FileSessionStore", "CookieSessionStore", "DatabaseSessionStore", "ArraySessionStore",
           "RedisSessionStore"]

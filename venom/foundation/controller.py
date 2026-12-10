"""Base controller.

Actions are plain methods. Their parameters are filled by type hint: a `ctx.*`
type is injected from the current Context, a Model subclass is route-model
bound, and a FormRequest validates before the action is entered.
"""

from __future__ import annotations

from typing import Any


class Controller:
    """Extend this. Generated controllers already do."""

    middleware: list[str] = []

    def authorize(this, ability: str, arguments: Any = None) -> Any:
        """Laravel's $this->authorize(): asks the Gate about the logged-in user and raises
        AuthorizationException (a 403 response, or the status the policy chose) when it says no.

            this.authorize('update', post)
            this.authorize('create', Post)
        """
        from venom_auth import Gate

        return Gate.authorize(ability, arguments)

    def authorizeForUser(this, user: Any, ability: str, arguments: Any = None) -> Any:
        """The same question about another user: this.authorizeForUser(user, 'update', post)."""
        from venom_auth import Gate

        return Gate.forUser(user).authorize(ability, arguments)

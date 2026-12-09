"""Base controller.

Actions are plain methods. Their parameters are filled by type hint: a `ctx.*`
type is injected from the current Context, a Model subclass is route-model
bound, and a FormRequest validates before the action is entered.
"""


class Controller:
    """Extend this. Generated controllers already do."""

    middleware: list[str] = []

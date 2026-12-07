"""Global helpers, the Piravel equivalent of Laravel's helpers.php."""

from typing import NoReturn


def throw(exception: BaseException) -> NoReturn:
    """`throw(NotFound('...'))`, so a beginner never has to meet `raise`."""
    raise exception

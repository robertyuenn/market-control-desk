"""Errors that stop the run. The message says what is wrong in plain words.

The number check is adapted from the sister project, equity-pnl-control (errors.py).
"""

from math import isfinite
from numbers import Real


class DeskError(RuntimeError):
    """Stops the work, because going on would give an answer that cannot be trusted."""


class SourceBlocked(DeskError):
    """The source refused us. We stop; we never pretend to be somebody else to get in."""

    def __init__(self, message: str, code: int = 0, said: str = ""):
        super().__init__(message)
        self.code = code  # the HTTP answer, or 0
        self.said = said  # the source's own words, if it gave any


class NotReady(DeskError):
    """The day's prices are not out yet. That is no fault; the next run asks again."""


def require_number(value: object, what: str, positive: bool = False) -> float:
    """Return value as a float, or stop if it is missing, text, True/False or infinite."""
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise DeskError(f"{what} must be a finite number, but it is {value!r}.")
    if positive and value <= 0:
        raise DeskError(f"{what} must be above zero, but it is {value!r}.")
    return float(value)

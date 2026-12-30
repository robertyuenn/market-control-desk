"""Explains one day's "desk less independent" difference, line by line, adding up to the total.

A break moves the P&L only on the days when its size changes. A break that ends today gives its
whole effect back, so the difference can be large on a day with few open breaks. Everything here is
worked out from the stored findings and lines, for any day of the book.
"""

from dataclasses import dataclass

from market_desk.book import CONTROL, DESK, Ledger
from market_desk.breaks import NAMES
from market_desk.planting import TYPED

STALE, FAR = 5, 6
NEW, MOVING, CLOSED, ONE_DAY, SMALL, LEFT = (
    "new", "moving", "closed", "one day only", "small", "left over",
)  # fmt: skip


@dataclass(frozen=True)
class Step:
    """One reason. before and after: its effect on the desk's value at the two closes, in USD."""

    state: str
    name: str
    item: str
    before: float
    after: float
    usd: float  # its part of the day's difference


def _findings(ledger: Ledger, day: str) -> dict[tuple[int, str], tuple[str, float]]:
    rows = ledger.store.db.execute(
        "SELECT number, item, symbol, effect FROM finding WHERE book = ? AND day = ?",
        (ledger.name, day),
    )
    return {(number, item): (symbol, effect) for number, item, symbol, effect in rows}


def _small_closes(ledger: Ledger, day: str, found: dict) -> float:
    """Closes that differ by less than the limits, so that no check reports them."""
    reported = {symbol for (number, _), (symbol, _) in found.items() if number in (STALE, FAR)}
    control = ledger.lines(CONTROL, day)
    return sum(
        line.quantity * (line.mark - control[symbol].mark)
        for symbol, line in ledger.lines(DESK, day).items()
        if symbol not in reported
    )


def day_difference(ledger: Ledger, day: str) -> float:
    """What the desk reports, less the independent P&L."""
    reported = sum(line.reported for line in ledger.lines(DESK, day).values())
    return reported - sum(line.total for line in ledger.lines(CONTROL, day).values())


def explain(ledger: Ledger, day: str, day_before: str) -> list[Step]:
    """The steps of one day, largest first, then the small differences and what is left over."""
    if not day_before:
        return []
    then, now = _findings(ledger, day_before), _findings(ledger, day)
    steps = []
    for key in sorted({*then, *now}):
        number, item = key
        if number == TYPED:
            if key in now:
                usd = now[key][1]
                steps.append(Step(ONE_DAY, NAMES[number], item, 0.0, usd, usd))
            continue
        before, after = (side.get(key, ("", 0.0))[1] for side in (then, now))
        state = NEW if key not in then else CLOSED if key not in now else MOVING
        steps.append(Step(state, NAMES[number], item, before, after, after - before))
    steps.sort(key=lambda step: -abs(step.usd))
    small = [_small_closes(ledger, *one) for one in ((day_before, then), (day, now))]
    steps.append(Step(SMALL, "Closes inside the limit", "all shares", *small, small[1] - small[0]))
    rest = day_difference(ledger, day) - sum(step.usd for step in steps)
    steps.append(Step(LEFT, "Prices within a cent, and rounding", "", 0.0, 0.0, rest))
    return steps

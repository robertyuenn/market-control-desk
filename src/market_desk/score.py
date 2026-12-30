"""Marks the checks against the answer key: found, missed, how fast, and false alarms.

This is the only place, apart from planting.py, that opens the key. It runs after the checks have
written their findings and changes nothing. Errors that are still running are left out, so that the
page never tells the reader what to look for.
"""

from dataclasses import dataclass

from market_desk.book import Ledger
from market_desk.breaks import NAMES
from market_desk.planting import TYPED, AnswerKey, Planted

RIGHT, SIDE_EFFECT, FALSE_ALARM = "right", "side effect", "false alarm"


@dataclass(frozen=True)
class Break:
    """One difference from the first day it was seen to the last."""

    number: int
    item: str
    symbol: str
    first: str
    last: str
    days: int
    effect: float  # on the last day seen
    largest: float
    open: bool


@dataclass(frozen=True)
class Marked:
    """One planted error and how the checks did."""

    error: Planted
    found_on: str  # "" when missed
    days_late: int
    usd: float  # the largest amount by which it moved the desk's value or P&L
    timing: str  # was its first day booked on schedule, or caught up later?


def breaks(ledger: Ledger) -> list[Break]:
    """Join findings on consecutive days."""
    days = [row[0] for row in ledger.days()]
    place = {day: number for number, day in enumerate(days)}
    rows = ledger.store.db.execute(
        "SELECT number, item, symbol, day, effect FROM finding WHERE book = ?"
        " ORDER BY number, item, day",
        (ledger.name,),
    )
    groups: list[list[tuple]] = []
    for row in rows:
        last = groups[-1][-1] if groups else None
        follows = last and last[:2] == row[:2] and place[row[3]] == place[last[3]] + 1
        if follows and row[0] != TYPED:  # each day's typed amount stands alone
            groups[-1].append(row)
        else:
            groups.append([row])
    return sorted(
        (
            Break(
                *group[0][:3], group[0][3], group[-1][3], len(group), group[-1][4],
                max((row[4] for row in group), key=abs), group[-1][3] == days[-1],
            )
            for group in groups
        ),
        key=lambda one: (one.first, one.number, one.item),
    )  # fmt: skip


def mark(ledger: Ledger, key: AnswerKey) -> tuple[list[Marked], list[tuple[Break, str]]]:
    """Return every finished error with its result, and every break with its kind."""
    days = ledger.days()
    place = {row[0]: number for number, row in enumerate(days)}
    timing = {row[0]: row[1] for row in days}
    fixed = key.fixed()
    effects: dict[int, float] = {}
    for error, usd in key.db.execute("SELECT error, usd FROM effect"):
        effects[error] = max(effects.get(error, 0.0), abs(usd))
    all_breaks = breaks(ledger)
    kinds = [FALSE_ALARM] * len(all_breaks)
    marked = []
    for error in key.errors(ledger.name):
        end = error.start if error.number == TYPED else fixed.get(error.id, "")
        last = place[end] if end else len(days) - 1
        found = ""
        for number, one in enumerate(all_breaks):
            if not place[error.start] <= place[one.first] <= last:
                continue
            if (one.number, one.item) == (error.number, error.item):
                kinds[number] = RIGHT
                found = found or one.first
            elif one.symbol == error.symbol and kinds[number] != RIGHT:
                kinds[number] = SIDE_EFFECT
        if end:
            late = place[found] - place[error.start] if found else 0
            usd = effects.get(error.id, 0.0)
            marked.append(Marked(error, found, late, usd, timing[error.start]))
    return marked, list(zip(all_breaks, kinds, strict=True))


def scorecard(
    marked: list[Marked], judged: list[tuple[Break, str]], days: set[str] | None = None
) -> list[dict]:
    """One row for each check. With days, only errors and breaks that began on those days."""
    if days is not None:
        marked = [one for one in marked if one.error.start in days]
        judged = [(one, kind) for one, kind in judged if one.first in days]
    rows = []
    for number, name in NAMES.items():
        mine = [one for one in marked if one.error.number == number]
        found = [one for one in mine if one.found_on]
        missed = [one for one in mine if not one.found_on]
        kinds = [kind for one, kind in judged if one.number == number]
        rows.append({
            "check": number,
            "name": name,
            "planted": len(mine),
            "found": len(found),
            "recall_percent": round(100 * len(found) / len(mine), 1) if mine else "",
            "found_later_than_first_day": sum(one.days_late > 0 for one in found),
            "side_effects": kinds.count(SIDE_EFFECT),
            "false_alarms": kinds.count(FALSE_ALARM),
            "planted_usd": round(sum(one.usd for one in mine)),
            "missed_usd": round(sum(one.usd for one in missed)),
        })  # fmt: skip
    return rows

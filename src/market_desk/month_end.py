"""The numbers of the month-end report. They come from the tables of the daily run.

Three sums must fit before anything is written: the value at the start plus the P&L is the value at
the end, the companies add up to the P&L, and the reasons add up to the difference.
"""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from market_desk.book import CAUSES, CONTROL, Ledger
from market_desk.errors import DeskError
from market_desk.reconcile import LEFT, MOVING, NEW, SMALL
from market_desk.statement_checks import CHECKS

ROUNDING = 0.02  # USD a day: the tables are rounded to cents


@dataclass(frozen=True)
class Month:
    month: str  # 2026-11
    kind: str  # trial or official
    days: list[dict]
    opening: float
    closing: float
    pnl: float
    desk_pnl: float
    causes: dict[str, float]
    companies: list[tuple[str, float]]  # largest gain first
    reasons: list[tuple[str, int, float]]  # name, breaks seen, part of the difference
    breaks: list[dict]
    open_at_end: dict[tuple[str, str], float]
    not_green: list[tuple[str, str, list[str]]]
    colours: Counter
    score: list[tuple[str, int, int, int, int, float]]
    filed: list[dict]
    flags: list[tuple[str, int]]
    missing: int

    @property
    def difference(self) -> float:
        return self.desk_pnl - self.pnl


def _rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise DeskError(f"{path.name} is missing. Do a daily run first.")
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def last_full_month(folder: Path) -> str:
    """The newest month that a later booked day shows to be over."""
    months = sorted({row["day"][:7] for row in _rows(folder / "daily_pnl.csv")})
    if len(months) < 2:
        raise DeskError("No month is complete yet.")
    return months[-2]


def read_month(folder: Path, ledger: Ledger, statuses: dict, month: str) -> Month:
    """Collect one month and check that it adds up. statuses holds each day's colour and reasons."""
    every = _rows(folder / "daily_pnl.csv")
    kind = every[-1]["count"]
    every = [row for row in every if row["count"] == kind]
    days = [row for row in every if row["day"].startswith(month)]
    if not days:
        raise DeskError(f"No day of {month} is booked in the current count.")
    first = every.index(days[0])
    pnl = sum(float(row["control_usd"]) for row in days)
    opening = float(
        every[first - 1]["control_value_usd"]
        if first
        else float(days[0]["control_value_usd"]) - float(days[0]["control_usd"])
    )
    closing = float(days[-1]["control_value_usd"])

    totals: dict[str, float] = defaultdict(float)
    for row in days:
        for symbol, line in ledger.lines(CONTROL, row["day"]).items():
            totals[symbol] += line.total

    steps = [row for row in _rows(folder / "differences.csv") if row["day"].startswith(month)]
    parts, seen = defaultdict(float), defaultdict(set)
    for row in steps:
        reason = (
            "Small differences and rounding" if row["state"] in (SMALL, LEFT) else row["reason"]
        )
        parts[reason] += float(row["part_of_difference_usd"])
        if row["state"] not in (SMALL, LEFT):
            seen[reason].add(row["item"])
    last = days[-1]["day"]
    result = Month(
        month=month,
        kind=kind,
        days=days,
        opening=opening,
        closing=closing,
        pnl=pnl,
        desk_pnl=sum(float(row["desk_reported_usd"]) for row in days),
        causes={name: sum(float(r[f"control_{name}_usd"]) for r in days) for name in CAUSES},
        companies=sorted(totals.items(), key=lambda pair: -pair[1]),
        reasons=sorted(
            ((name, len(seen[name]), usd) for name, usd in parts.items()), key=lambda r: -abs(r[2])
        ),
        breaks=[
            row
            for row in _rows(folder / "breaks.csv")
            if row["first_seen"] <= last and row["last_seen"] >= days[0]["day"]
        ],
        open_at_end={
            (row["reason"], row["item"]): float(row["effect_usd"])
            for row in steps
            if row["day"] == last and row["state"] in (NEW, MOVING)
        },
        not_green=[
            (row["day"], statuses[row["day"]][0], statuses[row["day"]][2])
            for row in days
            if statuses[row["day"]][0] != "green"
        ],
        colours=Counter(statuses[row["day"]][0] for row in days),
        score=_score(folder, kind),
        filed=[r for r in _rows(folder / "coverage.csv") if r["filed"].startswith(month)],
        flags=_flags(folder),
        missing=sum(int(row["missing"] or 0) for row in _rows(folder / "coverage.csv")),
    )
    _must_fit(result)
    return result


def _score(folder: Path, kind: str) -> list[tuple]:
    """Of the whole count, not of the month: an error can start in one month and end in the next."""
    groups: dict[str, list[dict]] = {}
    for row in _rows(folder / "scorecard.csv"):
        if row["count"] == kind:
            groups.setdefault(row["days_done"], []).append(row)
    names = ("planted", "found", "false_alarms", "missed_usd")
    return [
        (timing, int(rows[0]["number_of_days"]), *(sum(float(r[n]) for r in rows) for n in names))
        for timing, rows in groups.items()
    ]


def _flags(folder: Path) -> list[tuple[str, int]]:
    counts = Counter(
        flag for row in _rows(folder / "coverage.csv") for flag in row["flag_types"].split()
    )
    return [(CHECKS[name], counts[name]) for name in CHECKS if counts[name]]


def _must_fit(month: Month) -> None:
    room = ROUNDING * len(month.days)
    for what, gap in {
        "value at the start + P&L = value at the end": month.opening + month.pnl - month.closing,
        "causes = P&L": sum(month.causes.values()) - month.pnl,
        "companies = P&L": sum(usd for _, usd in month.companies) - month.pnl,
        "reasons = difference": sum(usd for *_, usd in month.reasons) - month.difference,
    }.items():
        if abs(gap) > room * 5:  # up to five rounded amounts a day
            raise DeskError(f"The month does not add up: {what}.")

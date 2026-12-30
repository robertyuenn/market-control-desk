"""Writes what a person reads about the portfolio: one part of the status page, and four tables."""

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from market_desk.book import CAUSES, CONTROL, DESK, Ledger
from market_desk.breaks import NAMES
from market_desk.planting import AnswerKey
from market_desk.portfolio import OFFICIAL, TRIAL_NAME, BookResult, known_books
from market_desk.reconcile import Step, day_difference, explain
from market_desk.report import write_table
from market_desk.score import FALSE_ALARM, breaks, mark, scorecard
from market_desk.store import Store

CAUSE_NAMES = {
    "price_pnl": "price moves",
    "trade_pnl": "new trades",
    "dividend_pnl": "dividends and spin-offs",
    "fee_pnl": "fees",
    "correction_pnl": "corrections of earlier days",
}
SHOWN_BREAKS = 10


@dataclass(frozen=True)
class BookSummary:
    """What the status file says about the portfolio. gap is a share of the independent value."""

    lines: list[str]
    open_breaks: int | None = None  # None when no day is booked
    gap: float = 0.0


def write_book(folder: Path, store: Store, key: AnswerKey, result: BookResult) -> BookSummary:
    """Write the tables of the current count, and sum up its last day."""
    base = result.name.removesuffix(TRIAL_NAME)
    counts = [
        (kind, Ledger(store, name))
        for name, _, kind, _ in known_books(store)
        if name in (base, base + TRIAL_NAME)
    ]
    ledger = Ledger(store, result.name)
    days = ledger.days()
    if not days:
        return BookSummary(["", "PORTFOLIO", f"  {result.waiting}"])
    _write_days(folder, counts)
    _write_positions(folder, ledger, days[-1][0])
    all_breaks = breaks(ledger)
    write_table(
        folder / "breaks.csv",
        ["check", "name", "item", "ticker", "first_seen", "last_seen", "age_days", "status",
         "effect_usd", "largest_usd"],
        [
            [b.number, NAMES[b.number], b.item, b.symbol, b.first, b.last, b.days,
             "open" if b.open else "closed", f"{b.effect:.2f}", f"{b.largest:.2f}"]
            for b in all_breaks
        ],
    )  # fmt: skip
    _write_scorecard(folder, counts, key)
    steps = _write_differences(folder, ledger, [row[0] for row in days])
    totals = _totals(ledger, key, days)
    still_open = [b for b in all_breaks if b.open]
    lines = _status(ledger, days, result, still_open, totals, steps)
    gap = day_difference(ledger, days[-1][0]) / days[-1][2]
    return BookSummary(lines, len(still_open), gap)


def _day_totals(ledger: Ledger, side: str, day: str) -> dict[str, float]:
    lines = ledger.lines(side, day).values()
    return {
        name: sum(getattr(line, name) for line in lines) for name in (*CAUSES, "total", "reported")
    }


def _write_days(folder: Path, counts: list[tuple[str, Ledger]]) -> None:
    rows = []
    every = [(kind, ledger, *day) for kind, ledger in counts for day in ledger.days()]
    for kind, ledger, day, timing, control_value, desk_value in every:
        control, desk = (_day_totals(ledger, side, day) for side in (CONTROL, DESK))
        rows.append(
            [kind, day, timing, f"{desk['reported']:.2f}", f"{control['total']:.2f}",
             f"{desk['reported'] - control['total']:.2f}",
             *(f"{control[cause]:.2f}" for cause in CAUSES),
             f"{desk_value:.2f}", f"{control_value:.2f}"]
        )  # fmt: skip
    write_table(
        folder / "daily_pnl.csv",
        ["count", "day", "timing", "desk_reported_usd", "control_usd", "difference_usd",
         *(f"control_{cause}_usd" for cause in CAUSES), "desk_value_usd", "control_value_usd"],
        rows,
    )  # fmt: skip


def _write_differences(folder: Path, ledger: Ledger, days: list[str]) -> list[Step]:
    """Every day's difference, step by step. Return the steps of the last day."""
    rows, steps = [], []
    for day_before, day in pairwise(days):
        steps = explain(ledger, day, day_before)
        rows += [
            [day, s.state, s.name, s.item, f"{s.before:.2f}", f"{s.after:.2f}", f"{s.usd:.2f}"]
            for s in steps
        ]
    write_table(
        folder / "differences.csv",
        ["day", "state", "reason", "item", "effect_day_before_usd", "effect_usd",
         "part_of_difference_usd"],
        rows,
    )  # fmt: skip
    return steps


def _write_positions(folder: Path, ledger: Ledger, day: str) -> None:
    control, desk = ledger.lines(CONTROL, day), ledger.lines(DESK, day)
    write_table(
        folder / "positions.csv",
        ["day", "ticker", "desk_shares", "control_shares", "desk_close", "control_close",
         "desk_value_usd", "control_value_usd"],
        [
            [day, symbol, f"{desk[symbol].quantity:.0f}", f"{line.quantity:.0f}",
             f"{desk[symbol].mark:.2f}", f"{line.mark:.2f}",
             f"{desk[symbol].quantity * desk[symbol].mark:.2f}",
             f"{line.quantity * line.mark:.2f}"]
            for symbol, line in control.items()
        ],
    )  # fmt: skip


def _write_scorecard(folder: Path, counts: list[tuple[str, Ledger]], key: AnswerKey) -> None:
    """Trial and official days, on schedule and caught up: four groups, never added together."""
    rows = []
    for kind, ledger in counts:
        marked, judged = mark(ledger, key)
        for timing in ("on schedule", "caught up"):
            mine = {row[0] for row in ledger.days() if row[1] == timing}
            for row in scorecard(marked, judged, mine):
                rows.append([kind, timing, len(mine), *row.values()])
    header = ["count", "days_done", "number_of_days", *scorecard([], [])[0]]
    write_table(folder / "scorecard.csv", header, rows)


def _totals(ledger: Ledger, key: AnswerKey, days: list) -> dict:
    marked, judged = mark(ledger, key)
    return {
        "planted": len(marked),
        "found": sum(bool(one.found_on) for one in marked),
        "missed_usd": sum(one.usd for one in marked if not one.found_on),
        "false": sum(kind == FALSE_ALARM for _, kind in judged),
        "on schedule": sum(row[1] == "on schedule" for row in days),
        "caught up": sum(row[1] == "caught up" for row in days),
    }


def _words(step: Step) -> str:
    return " ".join(filter(None, [f"{step.state}:", step.name, step.item]))[:52]


def _status(
    ledger: Ledger, days: list, result: BookResult, still_open: list, totals: dict, steps: list
) -> list[str]:
    day = days[-1][0]
    control, desk = (_day_totals(ledger, side, day) for side in (CONTROL, DESK))
    counts = "OFFICIAL" if result.kind == OFFICIAL else "TRIAL. Nothing here counts"
    if result.kind != OFFICIAL and result.official:
        counts += f". The official count opens on {result.official}"
    lines = [
        "",
        "PORTFOLIO (simulated, no real money, all in USD)",
        f"  Count {result.name}, opened {days[0][0]}: {counts}",
        f"  Days booked: {totals['on schedule']} on schedule, {totals['caught up']} caught up",
    ]
    base = result.name.removesuffix(TRIAL_NAME)
    others = {name.removesuffix(TRIAL_NAME) for name, *_ in known_books(ledger.store)} - {base}
    if result.started and others:
        lines.append("  A rule, the portfolio or the code changed, so A NEW COUNT STARTED.")
    if result.waiting:
        lines.append(f"  {result.waiting}")
    lines += [
        f"  {day}   desk reports {desk['reported']:>12,.2f}",
        f"               independent  {control['total']:>12,.2f}",
        f"               difference   {desk['reported'] - control['total']:>12,.2f}",
        *(f"    {_words(step):52} {round(step.usd, 2) + 0:>12,.2f}" for step in steps),
        "  Independent P&L by cause",
        *(f"    {CAUSE_NAMES[cause]:28} {control[cause]:>12,.2f}" for cause in CAUSES),
    ]
    movers = sorted(ledger.lines(CONTROL, day).values(), key=lambda line: -abs(line.total))[:3]
    lines.append("  Largest: " + ", ".join(f"{x.symbol} {x.total:+,.0f}" for x in movers))
    lines.append(f"  Open breaks: {len(still_open)}")
    for one in sorted(still_open, key=lambda b: -abs(b.effect))[:SHOWN_BREAKS]:
        lines.append(
            f"    {NAMES[one.number]}: {one.item}, USD {one.effect:+,.2f}, seen {one.days} day(s)"
        )
    lines += [
        f"  So far: {totals['found']} of {totals['planted']} finished planted errors were found,"
        f" {totals['false']} false alarms, USD {totals['missed_usd']:,.0f} missed."
        " See scorecard.csv",
    ]
    return lines

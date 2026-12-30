"""Runs the simulated portfolio day by day: both records, the checks, and the count they belong to.

A count is one opening of the book under one set of rules. Its name is a short code of the rules,
the portfolio and the code that uses them, so changing any of these starts a new count by itself.
"""

import hashlib
import random
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from market_desk.book import (
    CONTROL,
    DESK,
    DIVIDEND,
    SPINOFF,
    SPLIT,
    Ledger,
    event_bookings,
    invented_trades,
    opening_bookings,
    roll_forward,
    value_day,
)
from market_desk.breaks import find
from market_desk.errors import DeskError
from market_desk.planting import AnswerKey, Desk
from market_desk.sessions import NEW_YORK, next_open, sessions
from market_desk.settings import CONFIG
from market_desk.store import Store

FROZEN = ("book.py", "planting.py", "breaks.py", "portfolio.py")
OFFICIAL, TRIAL = "official", "trial"
TRIAL_NAME = "-trial"  # added to the name of a count for its trial on real prices


@dataclass(frozen=True)
class Plan:
    """The portfolio, the rules, and the code that names them."""

    portfolio: dict
    rules: dict
    name: str


def load_plan(folder: Path = CONFIG) -> Plan:
    """Read the two files, and work out the name of the count from everything that is frozen."""
    files = [folder / "rules.toml", folder / "portfolio.toml"]
    files += [Path(__file__).with_name(name) for name in FROZEN]
    digest = hashlib.sha256()
    for file in files:
        digest.update(file.read_bytes() + b"\0")
    rules, portfolio = (tomllib.loads(file.read_text(encoding="utf-8")) for file in files[:2])
    return Plan(portfolio, rules, digest.hexdigest()[:10])


@dataclass
class BookResult:
    """What the status page says about the portfolio."""

    name: str = ""
    kind: str = TRIAL
    opened: str = ""
    days: list[str] = field(default_factory=list)  # booked in this run
    waiting: str = ""
    started: bool = False  # this run opened a new count
    official: str = ""  # the first official day, if there is one


def advance(
    store: Store, key: AnswerKey, plan: Plan, now: datetime, target: date, run: str
) -> BookResult:
    """Open the book if needed, then book every finished day that is still missing, in order."""
    count = _current_count(plan, now, target, store)
    if count is None:
        waiting = "The portfolio is not approved yet, so no real-price book is open."
        return BookResult(plan.name, waiting=waiting)
    name, opened, kind, official = count
    result = BookResult(name, kind, str(opened), official=official)
    if opened > target:
        result.waiting = f"The book opens on {opened}."
        return result
    ledger = Ledger(store, name)
    done = {row[0] for row in ledger.days()}
    for day in sessions(opened, target):
        if str(day) in done:
            continue
        missing = [name for name in plan.portfolio["amounts"] if name not in _closes(store, day)]
        if missing:
            result.waiting = f"The book waits for {day}: no price for {', '.join(missing)}."
            break
        timing = "on schedule" if now < next_open(day) else "caught up"
        try:
            if not done:
                version = plan.rules["version"]
                store.db.execute(
                    "INSERT INTO book VALUES (?, ?, ?, ?, ?)",
                    (name, str(opened), kind, version, run),
                )
                result.started = True
            _book_day(ledger, key, plan, str(day), max(done, default=""), timing, run)
        except BaseException:
            store.rollback()
            key.db.rollback()
            raise
        # The key first. If the run dies between the two, doing the day again gives the same key.
        key.db.commit()
        store.commit()
        done.add(str(day))
        result.days.append(str(day))
    return result


def _current_count(
    plan: Plan, now: datetime, target: date, store: Store
) -> tuple[str, date, str, str] | None:
    """Name, opening day, kind and first official day of the count that target belongs to.

    Sample books open on a fixed day and are always a trial. On real prices a trial runs over all
    prices held until the official count opens. An official count never opens on a day already past.
    The two have different names, so nothing of the trial can get into the official count.
    """
    if _setup(store, "source") == "sample":
        return plan.name, plan.portfolio["sample_start"], TRIAL, ""
    wanted = plan.portfolio["official_start"]
    if not wanted:
        return None
    today = str(now.astimezone(NEW_YORK).date())
    # The first run that sees a count fixes its day, so that waiting cannot be used to choose one.
    first = date.fromisoformat(store.remember(f"count {plan.name}", max(str(wanted), today)))
    store.commit()
    official = sessions(first, first + timedelta(days=10))[0]
    if target >= official:
        return plan.name, official, OFFICIAL, str(official)
    opened = date.fromisoformat(_setup(store, "first_day") or str(target))
    opened = sessions(opened, opened + timedelta(days=10))[0]
    return plan.name + TRIAL_NAME, opened, TRIAL, str(official)


def _setup(store: Store, name: str) -> str:
    row = store.db.execute("SELECT value FROM setup WHERE name = ?", (name,)).fetchone()
    return row[0] if row else ""


def _closes(store: Store, day: date | str) -> dict[str, float]:
    return {symbol: close for symbol, (close, _) in store.prices_on(str(day)).items()}


def _book_day(
    ledger: Ledger, key: AnswerKey, plan: Plan, day: str, day_before: str, timing: str, run: str
) -> None:
    """Both records of one day, then the checks. Nothing is saved unless all of it works."""
    store, rules = ledger.store, plan.rules
    names = plan.portfolio["amounts"]
    prices = _closes(store, day)
    closes = {symbol: prices[symbol] for symbol in names}
    before = {side: ledger.lines(side, day_before) for side in (CONTROL, DESK)}
    opening = {side: ledger.value(side, day_before) if day_before else 0.0 for side in before}

    if not day_before:
        bookings = opening_bookings(plan.portfolio["capital"], names, closes, day)
        opening = dict.fromkeys(opening, float(plan.portfolio["capital"]))
        lines = value_day(day, {}, bookings, closes)
        desk_bookings, desk_lines = bookings, lines
    else:
        opened = ledger.days()[0][0]
        actions = {kind: store.actions(kind) for kind in (SPLIT, DIVIDEND, SPINOFF)}
        mine = {
            kind: {where: amount for where, amount in found.items() if where[0] in names}
            for kind, found in actions.items()
        }
        bookings = event_bookings(
            mine,
            lambda symbol, when: ledger.held_before(CONTROL, symbol, when),
            ledger.booked_events(CONTROL),
            closes,
            opened,
            day,
        )
        dice = random.Random(f"trades {ledger.name} {day}")
        cash = ledger.cash(CONTROL)
        splits = {b.symbol for b in bookings if b.kind == SPLIT}
        can_trade = {s: line for s, line in before[CONTROL].items() if s not in splits}
        bookings += invented_trades(dice, rules["trades"], can_trade, closes, cash, day)
        yesterday = {
            symbol: close for symbol, close in _closes(store, day_before).items() if symbol in names
        }
        lines = value_day(day, before[CONTROL], bookings, closes, yesterday)
    ledger.add_bookings(CONTROL, day, bookings, run)
    ledger.add_lines(CONTROL, day, lines, run)

    if day_before:
        desk = Desk(ledger, key, rules, day)
        desk_bookings, desk_lines = desk.work(bookings, closes, before[DESK])
    ledger.add_bookings(DESK, day, desk_bookings, run)
    ledger.add_lines(DESK, day, desk_lines, run)

    values = {side: ledger.value(side, day) for side in (CONTROL, DESK)}
    roll_forward(opening[CONTROL], lines, values[CONTROL], f"Control record, {day}")
    roll_forward(opening[DESK], desk_lines, values[DESK], f"Desk record, {day}")
    findings = find(ledger, day, day_before, rules["limits"]) if day_before else []
    store.db.executemany(
        "INSERT INTO finding VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (ledger.name, day, f.number, f.item, f.symbol, f.front, f.back, f.effect, run)
            for f in findings
        ],
    )
    store.db.execute(
        "INSERT INTO book_day VALUES (?, ?, ?, ?, ?, ?)",
        (ledger.name, day, timing, values[CONTROL], values[DESK], run),
    )


def known_books(store: Store) -> Iterable[tuple[str, str, str, int]]:
    """(name, opened, kind, version) of every count, oldest first."""
    return store.db.execute(
        "SELECT name, opened, kind, version FROM book ORDER BY rowid"
    ).fetchall()


def check_names(plan: Plan, tickers: set[str]) -> None:
    unknown = sorted(set(plan.portfolio["amounts"]) - tickers)
    if unknown:
        raise DeskError(f"The portfolio names shares we do not follow: {', '.join(unknown)}.")

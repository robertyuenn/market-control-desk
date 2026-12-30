"""Makes the front office's record: a copy of the true one, small honest differences, and errors.

The errors are planted at random. What was planted goes to the answer key, a separate file that
only this module and score.py open. breaks.py, which looks for errors, must never see it.
The idea and most error types come from the sister project, equity-pnl-control (plant.py).
"""

import json
import math
import random
import secrets
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

from market_desk.book import (
    CONTROL,
    DESK,
    DIVIDEND,
    SPLIT,
    TRADE,
    Booking,
    Ledger,
    Line,
    cancel,
    trade_booking,
    value_day,
)
from market_desk.sessions import sessions
from market_desk.store import open_append_only

ONE_SIDE, TWICE, QUANTITY, PRICE, STALE, CLOSE, DIVIDEND_ERROR, SPLIT_ERROR, TYPED = range(1, 10)
TRADE_ERRORS = (ONE_SIDE, TWICE, QUANTITY, PRICE)
KEY_TABLES = {
    "setup": "name TEXT PRIMARY KEY, value TEXT",
    "error": "id INTEGER PRIMARY KEY, book TEXT, number INTEGER, item TEXT, symbol TEXT,"
    " start TEXT, due TEXT, detail TEXT, how TEXT",
    "fixed": "error INTEGER PRIMARY KEY, day TEXT",
    "effect": "error INTEGER, day TEXT, usd REAL, PRIMARY KEY (error, day)",
}


@dataclass(frozen=True)
class Planted:
    """One error. due is the day on which the desk will put it right."""

    id: int
    number: int
    item: str
    symbol: str
    start: str
    due: str
    detail: str  # in words, for the person who reads the key
    how: dict  # what is needed to keep it going and to correct it


class AnswerKey:
    """The answer key. Nothing in it is ever changed, and the checks never open it."""

    def __init__(self, path: Path, seed: str | None = None):
        self.db = open_append_only(path, KEY_TABLES)
        self.db.execute(
            "INSERT OR IGNORE INTO setup VALUES ('seed', ?)", (seed or secrets.token_hex(16),)
        )
        self.db.commit()
        self.seed = self.db.execute("SELECT value FROM setup WHERE name = 'seed'").fetchone()[0]

    def close(self) -> None:
        self.db.close()

    def errors(self, book: str) -> list[Planted]:
        rows = self.db.execute(
            "SELECT id, number, item, symbol, start, due, detail, how FROM error WHERE book = ?"
            " ORDER BY id",
            (book,),
        )
        return [Planted(*rest, json.loads(how)) for *rest, how in rows]

    def fixed(self) -> dict[int, str]:
        """The day on which each error was put right."""
        return dict(self.db.execute("SELECT error, day FROM fixed"))

    def running(self, book: str, day: str) -> list[Planted]:
        """Errors that were open when this day began.

        What the key already says about this day is left out. That happens when a run stopped after
        writing the key; doing the day again gives the same errors, because the dice are the same.
        """
        done = {error for error, when in self.fixed().items() if when < day}
        return [e for e in self.errors(book) if e.start < day and e.id not in done]

    def next_id(self, book: str, day: str) -> int:
        return self.db.execute(
            "SELECT COALESCE(MAX(id), 0) + 1 FROM error WHERE NOT (book = ? AND start >= ?)",
            (book, day),
        ).fetchone()[0]


def drawn_size(dice: random.Random, limits: list[float]) -> float:
    """A size between the two limits, small ones more often, up or down."""
    low, high = (math.log(limit) for limit in limits)
    return math.exp(dice.uniform(low, high)) * dice.choice([-1, 1])


class Desk:
    """Builds the desk's bookings, closing prices and reported P&L for one day."""

    def __init__(self, ledger: Ledger, key: AnswerKey, rules: dict, day: str):
        self.ledger, self.key, self.rules, self.day = ledger, key, rules, day
        self.dice = random.Random(f"{key.seed} {ledger.name} {day}")
        self.errors: list[Planted] = []
        self.corrections: list[Booking] = []

    def work(
        self, bookings: list[Booking], closes: dict[str, float], before: dict[str, Line]
    ) -> tuple[list[Booking], dict[str, Line]]:
        """Return the desk's bookings and lines. The control's bookings are what really happened."""
        running = self.key.running(self.ledger.name, self.day)
        splits = {b.symbol for b in bookings if b.kind == SPLIT and b.belongs_to == self.day}
        still = []
        for error in running:
            # an open trade error is put right before a split changes the number of shares
            if error.due <= self.day or (error.number in TRADE_ERRORS and error.symbol in splits):
                self.corrections += self._correct(error)
                self.key.db.execute(
                    "INSERT OR IGNORE INTO fixed VALUES (?, ?)", (error.id, self.day)
                )
            else:
                still.append(error)

        mine = list(bookings)
        honest = self._honest_marks(closes)
        marks = dict(honest)
        for error in still:
            if error.number == STALE:
                marks[error.symbol] = before[error.symbol].mark
            elif error.number == CLOSE:
                marks[error.symbol] = self._wrong_close(honest[error.symbol], error.how["factor"])
        busy = {error.symbol for error in running}
        mine = self._plant_event(mine, busy)
        mine = self._plant_other(mine, marks, before, busy)
        mine += self.corrections
        lines = value_day(self.day, before, mine, marks)
        for error in self.errors:
            if error.number == TYPED:
                line = lines[error.symbol]
                typed = round(line.reported + error.how["usd"], 2)
                lines[error.symbol] = replace(line, reported=typed)
        self._write_key([*still, *self.errors], mine, lines, honest)
        return mine, lines

    # --- honest differences ---

    def _honest_marks(self, closes: dict[str, float]) -> dict[str, float]:
        """The desk's price record is not the control's, so a few closes differ a little."""
        dice, desk = random.Random(f"marks {self.key.seed} {self.day}"), self.rules["desk"]
        marks = {}
        for symbol, close in sorted(closes.items()):
            off, far, move = dice.random(), dice.random(), dice.uniform(-1, 1)
            most = desk["mark_off_most"] if off < desk["mark_off_chance"] else 0.0
            most = desk["mark_far_most"] if far < desk["mark_far_chance"] else most
            marks[symbol] = round(close * (1 + move * most), 2) if most else close
        return marks

    # --- planting ---

    def _note(self, number: int, item: str, symbol: str, detail: str, **how) -> Planted:
        days = 0 if number == TYPED else self.dice.choice(self.rules["errors"]["days_to_fix"])
        start = date.fromisoformat(self.day)
        due = sessions(start, start + timedelta(days=30))[days] if days else start
        first = self.key.next_id(self.ledger.name, self.day)
        error = Planted(
            first + len(self.errors), number, item, symbol, self.day, str(due), detail, how
        )
        self.errors.append(error)
        return error

    def _plant_event(self, mine: list[Booking], busy: set[str]) -> list[Booking]:
        """Perhaps get one of today's dividends or splits wrong."""
        chances = self.rules["errors"]
        for kind, chance in ((DIVIDEND, "dividend_chance"), (SPLIT, "split_chance")):
            due = [
                b
                for b in mine
                if b.kind == kind and b.belongs_to == self.day and b.symbol not in busy
            ]
            if not due or self.dice.random() >= chances[chance]:
                continue
            right = self.dice.choice(due)
            mine = [b for b in mine if b is not right]
            busy.add(right.symbol)
            if kind == SPLIT:
                self._note(SPLIT_ERROR, right.ref, right.symbol, "split not applied")
            elif self.dice.random() < 0.5:
                self._note(DIVIDEND_ERROR, right.ref, right.symbol, "dividend left out")
            else:
                factor = 1 + drawn_size(self.dice, chances["dividend"])
                wrong = replace(right, price=right.price * factor, cash=right.cash * factor)
                mine.append(wrong)
                detail = f"dividend {right.price:.4f} booked as {wrong.price:.4f}"
                self._note(DIVIDEND_ERROR, right.ref, right.symbol, detail)
        return mine

    def _plant_other(self, mine: list[Booking], marks: dict, before: dict, busy: set[str]):
        """Perhaps start one trade, price or hand-typed error today."""
        sizes = self.rules["errors"]
        if self.dice.random() >= sizes["chance"]:
            return mine
        trades = [b for b in mine if b.kind == TRADE and b.symbol not in busy]
        free = [symbol for symbol in sorted(before) if symbol not in busy]
        moved = [symbol for symbol in free if marks[symbol] != before[symbol].mark]
        kinds = [*(TRADE_ERRORS if trades else ()), *([STALE] if moved else ()),
                 *([CLOSE, TYPED] if free else ())]  # fmt: skip
        if not kinds:
            return mine
        number = self.dice.choice(kinds)
        if number in TRADE_ERRORS:
            return self._plant_trade(number, self.dice.choice(trades), mine)
        symbol = self.dice.choice(moved if number == STALE else free)
        old = marks[symbol]
        if number == STALE:
            marks[symbol] = before[symbol].mark
            self._note(STALE, symbol, symbol, f"close {old} left at {marks[symbol]}")
        elif number == CLOSE:
            factor = 1 + drawn_size(self.dice, sizes["close"])
            marks[symbol] = self._wrong_close(old, factor)
            detail = f"close {old} entered as {marks[symbol]}"
            self._note(CLOSE, symbol, symbol, detail, factor=factor)
        else:
            usd = round(drawn_size(self.dice, sizes["typed_usd"]), 2)
            self._note(TYPED, symbol, symbol, f"USD {usd:,.2f} typed into the P&L", usd=usd)
        return mine

    @staticmethod
    def _wrong_close(close: float, factor: float) -> float:
        wrong = round(close * factor, 2)
        return wrong if wrong != close else round(close + 0.01, 2)

    def _plant_trade(self, number: int, right: Booking, mine: list[Booking]) -> list[Booking]:
        others = [b for b in mine if b is not right]
        new_ref = f"{right.ref.rpartition('-')[0]}-{self.dice.randint(4, 9)}"
        quantity, price = right.quantity, right.price
        if number == ONE_SIDE:
            if self.dice.random() < 0.5:
                self._note(number, right.ref, right.symbol, "left out by the desk")
                return others
            extra = trade_booking(new_ref, right.symbol, -quantity, price, right.fee, self.day)
            self._note(number, new_ref, right.symbol, "booked by the desk only")
            return [*mine, extra]
        if number == TWICE:
            copy = replace(right, ref=self.dice.choice([right.ref, new_ref]))
            self._note(number, copy.ref, right.symbol, f"{right.ref} booked twice")
            return [*mine, copy]
        if number == QUANTITY:
            quantity = self.dice.choice([-quantity, quantity * 10, quantity + 10])
            detail = f"quantity {right.quantity:,.0f} booked as {quantity:,.0f}"
        else:
            price = round(
                price * (1 + drawn_size(self.dice, self.rules["errors"]["trade_price"])), 2
            )
            price = price if price != right.price else round(price + 0.01, 2)
            detail = f"price {right.price} booked as {price}"
        self._note(number, right.ref, right.symbol, detail)
        wrong = trade_booking(right.ref, right.symbol, quantity, price, right.fee, self.day)
        return [*others, wrong]

    # --- putting right ---

    def _correct(self, error: Planted) -> list[Booking]:
        """What the desk books on the day it finds out. Price errors just stop."""
        if error.number in (STALE, CLOSE, TYPED):
            return []
        right = self.ledger.bookings(CONTROL, error.item)
        wrong = self.ledger.bookings(DESK, error.item)
        if error.number == DIVIDEND_ERROR:
            gap = sum(b.cash for b in right) - sum(b.cash for b in wrong)
            return [replace(right[0], cash=gap)]
        if error.number == TWICE:
            return [cancel(wrong[-1])]
        return [*(cancel(b) for b in wrong), *right]

    # --- the answer key ---

    def _write_key(self, active, mine: list[Booking], lines: dict[str, Line], honest: dict):
        """Write what was planted, and how far each error moves the desk's value today.

        One share carries at most one error at a time, so the effect is the desk's line less the
        true line, both without the honest price differences.
        """
        db, name = self.key.db, self.ledger.name
        db.executemany(
            "INSERT OR IGNORE INTO error VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (e.id, name, e.number, e.item, e.symbol, e.start, e.due, e.detail,
                 json.dumps(e.how, sort_keys=True))
                for e in self.errors
            ],
        )  # fmt: skip
        control = self.ledger.lines(CONTROL, self.day)
        for error in active:
            if error.number == TYPED:
                usd = error.how["usd"]
            else:
                line, symbol = lines[error.symbol], error.symbol
                cash = self.ledger.cash(DESK, symbol) + sum(
                    b.cash for b in mine if b.symbol == symbol
                )
                true = control[symbol].quantity * honest[symbol] + self.ledger.cash(CONTROL, symbol)
                usd = line.quantity * line.mark + cash - true
            db.execute("INSERT OR IGNORE INTO effect VALUES (?, ?, ?)", (error.id, self.day, usd))

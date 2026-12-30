"""The simulated share portfolio: bookings, positions, and each day's P&L with its causes.

Both sides, the independent record ("control") and the front office ("desk"), use this same
arithmetic on their own bookings and their own closing prices. A gain is positive. All in USD.

Everything that happens is a booking: opening purchase, trade, cancellation, split, dividend. A
position is the sum of its bookings, so a day can always be worked out again from the start.
"""

import random
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace

from market_desk.errors import DeskError
from market_desk.store import Store

CONTROL, DESK = "control", "desk"
SIDES = (CONTROL, DESK)
CAPITAL, OPENING, TRADE, CANCEL, SPLIT, DIVIDEND, SPINOFF = (
    "capital", "opening", "trade", "cancel", "split", "dividend", "spinoff",
)  # fmt: skip
CENT = 0.005


@dataclass(frozen=True)
class Booking:
    """One entry. quantity is in shares, bought is positive. cash already includes the fee."""

    kind: str
    ref: str
    symbol: str
    quantity: float
    price: float
    cash: float
    fee: float
    belongs_to: str  # the day it should have been booked


@dataclass(frozen=True)
class Line:
    """One share on one side at one close, and why its value changed that day."""

    symbol: str
    quantity: float
    mark: float
    price_pnl: float = 0.0
    trade_pnl: float = 0.0
    dividend_pnl: float = 0.0
    fee_pnl: float = 0.0
    correction_pnl: float = 0.0  # belongs to an earlier day but became known today
    total: float = 0.0
    reported: float = 0.0  # what the side says its P&L is; the desk can be wrong here


CAUSES = ("price_pnl", "trade_pnl", "dividend_pnl", "fee_pnl", "correction_pnl")


def trade_booking(
    ref: str, symbol: str, quantity: float, price: float, fee: float, day: str, kind: str = TRADE
) -> Booking:
    return Booking(kind, ref, symbol, quantity, price, -quantity * price - fee, fee, day)


def cancel(booking: Booking) -> Booking:
    """The opposite of a booking, so that the two together leave nothing."""
    return replace(
        booking, kind=CANCEL, quantity=-booking.quantity, cash=-booking.cash, fee=-booking.fee
    )


def value_day(
    day: str,
    before: dict[str, Line],
    bookings: Iterable[Booking],
    marks: dict[str, float],
    corrected: dict[str, float] | None = None,
) -> dict[str, Line]:
    """Work out one side's day. corrected holds yesterday's closes as they are known today."""
    today = defaultdict(list)
    for booking in bookings:
        if booking.symbol:
            today[booking.symbol].append(booking)
    lines = {}
    for symbol in sorted({*before, *today}):
        mark = marks[symbol]
        old = before.get(symbol, Line(symbol, 0.0, mark))
        opening = (corrected or {}).get(symbol, old.mark)
        quantity, causes = old.quantity, dict.fromkeys(CAUSES, 0.0)
        causes["price_pnl"] = old.quantity * (mark - opening)
        causes["correction_pnl"] = old.quantity * (opening - old.mark)
        for one in today[symbol]:
            quantity += one.quantity
            gain = one.quantity * mark + one.cash + one.fee
            if one.belongs_to < day:
                causes["correction_pnl"] += gain - one.fee
                continue
            causes["fee_pnl"] -= one.fee
            name = {
                SPLIT: "price_pnl", DIVIDEND: "dividend_pnl", SPINOFF: "dividend_pnl",
            }.get(one.kind, "trade_pnl")  # fmt: skip
            causes[name] += gain
        total = sum(causes.values())
        lines[symbol] = Line(symbol, quantity, mark, **causes, total=total, reported=total)
    return lines


# --- the independent record ---


def opening_bookings(capital: float, amounts: dict[str, float], closes: dict, day: str):
    """Buy whole shares at the first close. The rest stays in cash."""
    bookings = [Booking(CAPITAL, "capital", "", 0.0, 0.0, float(capital), 0.0, day)]
    for symbol, amount in amounts.items():
        shares = float(amount // closes[symbol])
        if shares < 1:
            raise DeskError(f"{symbol}: USD {amount:,} does not buy one share.")
        ref = f"open {symbol}"
        bookings.append(trade_booking(ref, symbol, shares, closes[symbol], 0.0, day, OPENING))
    return bookings


def invented_trades(
    dice: random.Random, rules: dict, lines: dict[str, Line], closes: dict, cash: float, day: str
) -> list[Booking]:
    """A few small trades, each in a different share. They never sell out a line or borrow cash."""
    names = [symbol for symbol, line in sorted(lines.items()) if line.quantity >= 1]
    picked = [name for name in dice.sample(names, rules["chances"])]
    bookings = []
    for number, symbol in enumerate(picked, 1):
        happens, buys = dice.random() < rules["chance"], dice.random() < 0.5
        share = dice.uniform(rules["size_low"], rules["size_high"])
        price = round(closes[symbol] * (1 + dice.uniform(-1, 1) * rules["price_off"]), 2)
        if not happens:
            continue
        shares = float(max(1, round(lines[symbol].quantity * share)))
        if buys and shares * price > cash / 2:
            buys = False
        if not buys and shares >= lines[symbol].quantity:
            continue
        fee = round(max(rules["fee_least"], rules["fee_per_share"] * shares), 2)
        ref = f"T{day.replace('-', '')}-{number}"
        one = trade_booking(ref, symbol, shares if buys else -shares, price, fee, day)
        cash += one.cash
        bookings.append(one)
    return bookings


def event_bookings(
    actions: dict[str, dict[tuple[str, str], float]],
    held_before: Iterable,
    booked: dict[str, tuple[float, float]],
    closes: dict[str, float],
    opened: str,
    day: str,
) -> list[Booking]:
    """Splits, dividends and spin-offs that are due and not booked yet, whole or in part.

    A spin-off is booked like a dividend: the new company's shares are taken as sold at their first
    close. Its amount is in USD for one share held before the ex-date, so before any split that day.

    actions maps kind to {(symbol, ex-date): amount}. held_before(symbol, ex-date) gives the shares
    held at the close before the ex-date. booked maps a reference to (shares, cash) so far. An event
    reported late, or changed later, is booked now, for the difference only.
    """
    bookings = []
    for kind in (SPLIT, DIVIDEND, SPINOFF):
        for (symbol, ex_date), amount in sorted(actions.get(kind, {}).items()):
            if not opened < ex_date <= day:
                continue
            shares = held_before(symbol, ex_date)
            if not shares:
                continue
            ref = f"{kind} {symbol} {ex_date}"
            old_shares, old_cash = booked.get(ref, (0.0, 0.0))
            if kind != SPLIT:
                more, cash, price = 0.0, shares * amount - old_cash, amount
            else:
                whole = float((shares * amount + 1e-9) // 1)
                part = shares * amount - whole  # a part of a share is paid out in cash
                more, price = whole - shares - old_shares, amount
                cash = 0.0 if old_shares else (part * closes[symbol] if part > 1e-6 else 0.0)
            if abs(more) > 1e-9 or abs(cash) > CENT:
                bookings.append(Booking(kind, ref, symbol, more, price, cash, 0.0, ex_date))
    return bookings


# --- reading and writing ---


class Ledger:
    """The rows of one book in the store."""

    def __init__(self, store: Store, name: str):
        self.store, self.name = store, name

    def days(self) -> list[tuple[str, str, float, float]]:
        """(day, timing, control value, desk value) of every day booked."""
        return self.store.db.execute(
            "SELECT day, timing, control_value, desk_value FROM book_day WHERE book = ?"
            " ORDER BY day",
            (self.name,),
        ).fetchall()

    def lines(self, side: str, day: str) -> dict[str, Line]:
        rows = self.store.db.execute(
            f"SELECT symbol, quantity, mark, {', '.join(CAUSES)}, total, reported FROM line"
            " WHERE book = ? AND side = ? AND day = ? ORDER BY symbol",
            (self.name, side, day),
        )
        return {row[0]: Line(*row) for row in rows}

    def held_before(self, side: str, symbol: str, day: str) -> float:
        row = self.store.db.execute(
            "SELECT quantity FROM line WHERE book = ? AND side = ? AND symbol = ? AND day < ?"
            " ORDER BY day DESC LIMIT 1",
            (self.name, side, symbol, day),
        ).fetchone()
        return row[0] if row else 0.0

    def cash(self, side: str, symbol: str | None = None) -> float:
        """All cash booked so far, or only what came from one share."""
        where, more = (" AND symbol = ?", (symbol,)) if symbol else ("", ())
        return self.store.db.execute(
            f"SELECT COALESCE(SUM(cash), 0) FROM booking WHERE book = ? AND side = ?{where}",
            (self.name, side, *more),
        ).fetchone()[0]

    def booked_events(self, side: str) -> dict[str, tuple[float, float]]:
        rows = self.store.db.execute(
            "SELECT ref, SUM(quantity), SUM(cash) FROM booking WHERE book = ? AND side = ?"
            " AND kind IN (?, ?, ?) GROUP BY ref",
            (self.name, side, SPLIT, DIVIDEND, SPINOFF),
        )
        return {ref: (quantity, cash) for ref, quantity, cash in rows}

    def bookings(self, side: str, ref: str) -> list[Booking]:
        rows = self.store.db.execute(
            "SELECT kind, ref, symbol, quantity, price, cash, fee, belongs_to FROM booking"
            " WHERE book = ? AND side = ? AND ref = ? ORDER BY id",
            (self.name, side, ref),
        )
        return [Booking(*row) for row in rows]

    def add_bookings(self, side: str, day: str, bookings: list[Booking], run: str) -> None:
        self.store.db.executemany(
            "INSERT INTO booking (book, side, day, kind, ref, symbol, quantity, price, cash, fee,"
            " belongs_to, run) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (self.name, side, day, b.kind, b.ref, b.symbol, b.quantity, b.price, b.cash, b.fee,
                 b.belongs_to, run)
                for b in bookings
            ],
        )  # fmt: skip

    def add_lines(self, side: str, day: str, lines: dict[str, Line], run: str) -> None:
        self.store.db.executemany(
            f"INSERT INTO line (book, side, day, symbol, quantity, mark, {', '.join(CAUSES)},"
            " total, reported, run) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (self.name, side, day, x.symbol, x.quantity, x.mark,
                 *(getattr(x, cause) for cause in CAUSES), x.total, x.reported, run)
                for x in lines.values()
            ],
        )  # fmt: skip

    def value(self, side: str, day: str) -> float:
        """Value from the bookings alone: every share ever booked at today's close, plus cash.

        This does not use the stored lines' quantities, so it can check them.
        """
        rows = self.store.db.execute(
            "SELECT symbol, SUM(quantity) FROM booking WHERE book = ? AND side = ? AND symbol != ''"
            " GROUP BY symbol",
            (self.name, side),
        ).fetchall()
        marks = {symbol: line.mark for symbol, line in self.lines(side, day).items()}
        return sum(quantity * marks[symbol] for symbol, quantity in rows) + self.cash(side)


def roll_forward(opening: float, lines: dict[str, Line], closing: float, what: str) -> None:
    """Opening value plus the day's P&L must be the closing value. If not, stop."""
    gap = opening + sum(line.total for line in lines.values()) - closing
    if abs(gap) > 0.01:
        raise DeskError(f"{what}: the P&L does not roll forward; USD {gap:,.2f} is left over.")

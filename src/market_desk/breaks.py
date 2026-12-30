"""Compares the desk's record with the independent one, and lists every difference.

These checks see the two records and the limits. They never see what was planted.

A finding is one difference on one day. A difference that lasts is one break that gets older.
effect = how far it moves the desk's total value (shares plus cash) from the independent value, in
USD. Positive: the desk shows too much. For check 9 it is the unsupported part of one day's P&L.
"""

from dataclasses import dataclass

from market_desk.book import CONTROL, DESK, SPLIT, Ledger, Line

NAMES = {
    1: "Trade on one side only",
    2: "Trade booked twice",
    3: "Wrong quantity or sign",
    4: "Wrong trade price",
    5: "Stale close",
    6: "Close away from the independent price",
    7: "Dividend missed or wrong",
    8: "Split missed or wrong",
    9: "Reported P&L without support",
    10: "Difference that no other check explains",
}
WHOLE_BOOK = "BOOK"
INSIDE_LIMIT = 0  # a difference too small to report; it is still counted as explained


@dataclass(frozen=True)
class Finding:
    """One difference on one day. front is the desk's value, back the independent one."""

    number: int
    item: str
    symbol: str
    front: float
    back: float
    effect: float


@dataclass(frozen=True)
class Net:
    """One trade reference on one side: how often it is booked, and what is left of it."""

    symbol: str
    times: int
    quantity: float
    cash: float
    fee: float
    price: float
    day: str


def find(ledger: Ledger, day: str, day_before: str, limits: dict) -> list[Finding]:
    """Every difference at one close."""
    control, desk = ledger.lines(CONTROL, day), ledger.lines(DESK, day)
    differences = [
        *_trades(ledger, control, limits),
        *_closes(control, desk, ledger.lines(DESK, day_before), limits),
        *_events(ledger, control, limits),
    ]
    front, back = ledger.value(DESK, day), ledger.value(CONTROL, day)
    rest = front - back - sum(one.effect for one in differences)
    findings = [one for one in differences if one.number != INSIDE_LIMIT]
    findings += _reported(desk, limits)
    if abs(rest) > limits["pnl_usd"]:
        findings.append(Finding(10, WHOLE_BOOK, "", front, back, rest))
    return findings


def _nets(ledger: Ledger, side: str) -> dict[str, Net]:
    rows = ledger.store.db.execute(
        "SELECT ref, symbol, SUM(CASE kind WHEN 'cancel' THEN -1 ELSE 1 END), SUM(quantity),"
        " SUM(cash), SUM(fee), MIN(belongs_to) FROM booking WHERE book = ? AND side = ?"
        " AND kind IN ('trade', 'cancel') GROUP BY ref, symbol",
        (ledger.name, side),
    )
    nets = {}
    for ref, symbol, times, quantity, cash, fee, day in rows:
        price = -(cash + fee) / quantity if quantity else 0.0
        nets[ref] = Net(symbol, times, quantity, cash, fee, price, day)
    return {ref: net for ref, net in nets.items() if net.times}


def _trades(ledger: Ledger, control: dict[str, Line], limits: dict) -> list[Finding]:
    ours, theirs = _nets(ledger, CONTROL), _nets(ledger, DESK)
    none = Net("", 0, 0.0, 0.0, 0.0, 0.0, "")
    findings = []
    for ref in sorted({*ours, *theirs}):
        back, front = ours.get(ref, none), theirs.get(ref, none)
        symbol = back.symbol or front.symbol
        mark = control[symbol].mark
        effect = (front.quantity - back.quantity) * mark + front.cash - back.cash
        if not back.times or not front.times:
            twin = any(
                (net.symbol, net.day, net.quantity, round(net.price, 4))
                == (front.symbol, front.day, front.quantity, round(front.price, 4))
                for other, net in theirs.items()
                if other != ref and other in ours
            )
            number = 2 if front.times and twin else 1
            findings.append(Finding(number, ref, symbol, front.quantity, back.quantity, effect))
        elif front.times > back.times:
            findings.append(Finding(2, ref, symbol, front.quantity, back.quantity, effect))
        elif abs(front.quantity - back.quantity) > 1e-6:
            findings.append(Finding(3, ref, symbol, front.quantity, back.quantity, effect))
        elif abs(front.price - back.price) > 1e-6:
            far = abs(front.price - back.price) > limits["trade_price_usd"] + 1e-6
            number = 4 if far else INSIDE_LIMIT
            findings.append(Finding(number, ref, symbol, front.price, back.price, effect))
    return findings


def _closes(control: dict, desk: dict, desk_before: dict, limits: dict) -> list[Finding]:
    findings = []
    for symbol, front in desk.items():
        back = control[symbol]
        off = abs(front.mark / back.mark - 1)
        old = desk_before.get(symbol)
        if old and front.mark == old.mark and off > limits["stale_share"]:
            number = 5
        elif off > limits["close_share"]:
            number = 6
        else:
            number = INSIDE_LIMIT
        effect = front.quantity * (front.mark - back.mark)
        findings.append(Finding(number, symbol, symbol, front.mark, back.mark, effect))
    return findings


def _events(ledger: Ledger, control: dict[str, Line], limits: dict) -> list[Finding]:
    """Splits by number of shares, dividends by cash."""
    ours, theirs = ledger.booked_events(CONTROL), ledger.booked_events(DESK)
    findings = []
    for ref in sorted({*ours, *theirs}):
        kind, symbol, _ = ref.split()
        (back_shares, back_cash), (shares, cash) = (
            side.get(ref, (0.0, 0.0)) for side in (ours, theirs)
        )
        effect = (shares - back_shares) * control[symbol].mark + cash - back_cash
        if kind == SPLIT and abs(shares - back_shares) > 1e-6:
            findings.append(Finding(8, ref, symbol, shares, back_shares, effect))
        elif abs(cash - back_cash) > limits["dividend_usd"]:
            number = 8 if kind == SPLIT else 7
            findings.append(Finding(number, ref, symbol, cash, back_cash, effect))
    return findings


def _reported(desk: dict[str, Line], limits: dict) -> list[Finding]:
    """What the desk reports, against what its own bookings and prices support."""
    return [
        Finding(9, symbol, symbol, line.reported, line.total, line.reported - line.total)
        for symbol, line in desk.items()
        if abs(line.reported - line.total) > limits["pnl_usd"]
    ]

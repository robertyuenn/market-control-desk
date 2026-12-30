"""One day's P&L by hand, and what must never pass quietly."""

import pytest

from market_desk.book import (
    DIVIDEND,
    SPINOFF,
    SPLIT,
    Booking,
    Line,
    cancel,
    event_bookings,
    roll_forward,
    trade_booking,
    value_day,
)
from market_desk.errors import DeskError

DAY, EARLIER = "2026-12-16", "2026-12-15"
HELD = {"ONE": Line("ONE", 100.0, 50.0)}


def test_a_day_by_hand():
    """100 shares at 50, close 52: +200. Buy 10 at 51, fee 1: +10 and -1. Dividend 0.5: +50."""
    bookings = [
        trade_booking("T1", "ONE", 10.0, 51.0, 1.0, DAY),
        Booking(DIVIDEND, "dividend ONE", "ONE", 0.0, 0.5, 50.0, 0.0, DAY),
    ]
    line = value_day(DAY, HELD, bookings, {"ONE": 52.0})["ONE"]
    assert (line.quantity, line.price_pnl, line.trade_pnl) == (110, 200, 10)
    assert (line.dividend_pnl, line.fee_pnl, line.correction_pnl) == (50, -1, 0)
    assert line.total == 259
    cash = sum(b.cash for b in bookings)
    roll_forward(5_000, {"ONE": line}, 110 * 52 + cash, "test")


def test_a_split_is_no_gain_and_a_part_of_a_share_is_paid_in_cash():
    """3 for 2 on 101 shares gives 151 and half a share. The price falls from 60 to 40."""
    held = {"ONE": Line("ONE", 101.0, 60.0)}
    split = event_bookings(
        {SPLIT: {("ONE", DAY): 1.5}, DIVIDEND: {}}, lambda *_: 101.0, {}, {"ONE": 40.0},
        "2026-12-01", DAY,
    )  # fmt: skip
    assert [(b.quantity, b.cash) for b in split] == [(50, 20)]
    line = value_day(DAY, held, split, {"ONE": 40.0})["ONE"]
    assert (line.quantity, line.total) == (151, 0)


def test_a_dividend_reported_late_or_changed_is_booked_for_the_difference():
    actions = {SPLIT: {}, DIVIDEND: {("ONE", EARLIER): 0.7, ("ONE", "2026-12-01"): 9.0}}
    ref = f"dividend ONE {EARLIER}"

    def due(booked):
        return event_bookings(actions, lambda *_: 100.0, booked, {"ONE": 52.0}, "2026-12-01", DAY)

    assert [(b.ref, b.cash) for b in due({})] == [(ref, 70.0)]  # none from before the opening
    assert due({ref: (0.0, 50.0)})[0].cash == pytest.approx(20)
    assert due({ref: (0.0, 70.0)}) == []
    line = value_day(DAY, HELD, due({}), {"ONE": 50.0})["ONE"]
    assert (line.correction_pnl, line.dividend_pnl) == (70, 0)


def test_a_corrected_close_shows_as_a_correction_not_as_a_price_move():
    """Yesterday was booked at 50, but is now known to be 51. Today closes at 52."""
    line = value_day(DAY, HELD, [], {"ONE": 52.0}, {"ONE": 51.0})["ONE"]
    assert (line.price_pnl, line.correction_pnl, line.total) == (100, 100, 200)


def test_a_cancellation_leaves_nothing_but_the_days_between():
    wrong = trade_booking("T1", "ONE", 10.0, 51.0, 1.0, EARLIER)
    line = value_day(DAY, {"ONE": Line("ONE", 110.0, 52.0)}, [cancel(wrong)], {"ONE": 53.0})["ONE"]
    assert line.quantity == 100
    assert line.correction_pnl == pytest.approx(-10 * 53 + 10 * 51 + 1)


def test_a_value_that_does_not_roll_forward_stops_the_run():
    line = value_day(DAY, HELD, [], {"ONE": 52.0})
    with pytest.raises(DeskError, match="does not roll forward"):
        roll_forward(5_000, line, 5_200.02, "Control")


def test_a_spin_off_and_a_reverse_split_on_one_day_are_no_loss():
    """100 shares at 50. One new share for two old, worth 30: 15 for each old share, USD 1,500.
    Then two old shares become one. It closes at 72, which is 36 for each old one: a gain of 1."""
    actions = {SPLIT: {("ONE", DAY): 0.5}, DIVIDEND: {}, SPINOFF: {("ONE", DAY): 15.0}}
    closes = {"ONE": 72.0}
    due = event_bookings(actions, lambda *_: 100.0, {}, closes, "2026-12-01", DAY)
    assert [(b.kind, b.quantity, b.cash) for b in due] == [(SPLIT, -50, 0), (SPINOFF, 0, 1500)]
    line = value_day(DAY, HELD, due, closes)["ONE"]
    assert (line.quantity, line.price_pnl, line.dividend_pnl) == (50, -1400, 1500)
    assert line.total == 100
    booked = {b.ref: (b.quantity, b.cash) for b in due}
    assert event_bookings(actions, lambda *_: 100.0, booked, closes, "2026-12-01", DAY) == []

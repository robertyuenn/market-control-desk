"""The day's difference, explained line by line, for every day of a busy book."""

from datetime import date
from itertools import pairwise

import pytest
from test_portfolio import go, with_rules

from market_desk.book import DESK, Ledger
from market_desk.reconcile import CLOSED, LEFT, MOVING, NEW, day_difference, explain


@pytest.mark.parametrize("chance", [0.4, 1.0])
def test_the_steps_add_up_and_leave_only_rounding(tmp_path, chance):
    plan = with_rules(chance=chance, dividend_chance=1.0, split_chance=1.0)
    splits = {("NVDA", date(2026, 11, 16)): 3.0, ("AMT", date(2026, 12, 7)): 0.1}
    store, _, _ = go(tmp_path, date(2026, 12, 29), plan, splits=splits)
    ledger = Ledger(store, plan.name)
    states = set()
    for day_before, day in pairwise(row[0] for row in ledger.days()):
        steps = explain(ledger, day, day_before)
        states |= {step.state for step in steps}
        assert sum(step.usd for step in steps) == pytest.approx(day_difference(ledger, day))
        # One cent on each share of one trade is the most that may be left without a name.
        most = 1 + 0.02 * max(line.quantity for line in ledger.lines(DESK, day).values())
        assert steps[-1].state == LEFT and abs(steps[-1].usd) < most
    assert {NEW, MOVING, CLOSED} <= states


def test_a_closed_break_gives_its_whole_effect_back(tmp_path):
    store, _, _ = go(tmp_path, date(2026, 12, 29))
    ledger = Ledger(store, store.db.execute("SELECT name FROM book").fetchone()[0])
    days = [row[0] for row in ledger.days()]
    closed = [
        step
        for day_before, day in pairwise(days)
        for step in explain(ledger, day, day_before)
        if step.state == CLOSED
    ]
    assert closed and all(step.after == 0 and step.usd == -step.before for step in closed)

"""The portfolio day by day: repeatable, blind to the answer key, and honest about its count."""

import ast
import copy
import inspect
from collections import Counter
from dataclasses import replace
from datetime import date

import pytest
from helpers import new_york, open_store

from market_desk import breaks as breaks_module
from market_desk.book import CONTROL, DESK, Ledger
from market_desk.book_report import write_book
from market_desk.breaks import NAMES
from market_desk.planting import AnswerKey
from market_desk.portfolio import OFFICIAL, TRIAL, TRIAL_NAME, advance, load_plan
from market_desk.prices import SampleSource
from market_desk.score import mark, scorecard
from market_desk.sessions import sessions
from market_desk.settings import CONFIG

PLAN = load_plan()
NAMES_HELD = list(PLAN.portfolio["amounts"])
FIRST = PLAN.portfolio["sample_start"]


def market(store, last, **more):
    source = SampleSource(since=FIRST, **more)
    for bar in source.bars(NAMES_HELD, sessions(FIRST, last)):
        store.save_price(bar.symbol, str(bar.day), bar.close, bar.volume, "m")
    for one in source.actions(NAMES_HELD, FIRST, last):
        store.save_action(one.symbol, str(one.day), one.kind, one.amount, "m")


def go(folder, last, plan=PLAN, seed="1", when=None, store=None, load=True, **more):
    store = store or open_store(folder)
    key = AnswerKey(folder / "key.sqlite", seed)
    if load:
        market(store, last, **more)
    result = advance(store, key, plan, new_york(when or f"{last}T21:00"), last, "r")
    return store, key, result


def with_rules(**errors):
    rules = copy.deepcopy(PLAN.rules)
    rules["errors"].update(errors)
    return replace(PLAN, rules=rules)


def content(store):
    return [
        store.db.execute(f"SELECT {names} FROM {table} ORDER BY {names}").fetchall()
        for table, names in {
            "booking": "side, day, kind, ref, symbol, quantity, price, cash, fee, belongs_to",
            "line": "side, day, symbol, quantity, mark, total, reported",
            "finding": "day, number, item, front, back, effect",
        }.items()
    ]


def test_a_gap_gives_the_same_book_as_daily_runs(tmp_path):
    days = sessions(FIRST, date(2026, 11, 20))
    split = {"splits": {("NVDA", date(2026, 11, 16)): 3.0}}
    for day in days:
        daily, daily_key, _ = go(tmp_path / "daily", day, **split)
    late, late_key, result = go(tmp_path / "late", days[-1], **split)
    assert len(result.days) == len(days)
    assert content(late) == content(daily)
    query = "SELECT * FROM error ORDER BY id"
    assert late_key.db.execute(query).fetchall() == daily_key.db.execute(query).fetchall()
    timing = [Counter(row[1] for row in Ledger(one, PLAN.name).days()) for one in (daily, late)]
    assert timing[0] == {"on schedule": len(days)}
    assert timing[1] == {"caught up": len(days) - 1, "on schedule": 1}
    code = late.fingerprint()
    _, _, again = go(tmp_path / "late", days[-1], **split)
    assert again.days == [] and late.fingerprint() == code


def test_every_kind_of_error_is_found_and_nothing_is_left_unexplained(tmp_path):
    plan = with_rules(
        chance=1.0, dividend_chance=1.0, split_chance=1.0, close=[0.01, 0.1],
        trade_price=[0.01, 0.1],
    )  # fmt: skip
    splits = {("NVDA", date(2026, 11, 16)): 3.0, ("AMT", date(2026, 12, 7)): 0.1}
    store, key, _ = go(tmp_path, date(2026, 12, 29), plan, splits=splits)
    ledger = Ledger(store, plan.name)
    rows = {row["check"]: row for row in scorecard(*mark(ledger, key))}
    for number in range(1, 10):
        assert rows[number]["planted"] > 0, NAMES[number]
        if number != 5:  # a stale close shows only once the real price has moved
            assert rows[number]["found"] == rows[number]["planted"], NAMES[number]
    assert rows[10]["false_alarms"] == rows[10]["side_effects"] == 0


def test_without_errors_and_differences_both_records_agree(tmp_path):
    plan = with_rules(chance=0.0, dividend_chance=0.0, split_chance=0.0)
    plan.rules["desk"].update(mark_off_chance=0.0, mark_far_chance=0.0)
    splits = {("NVDA", date(2026, 11, 16)): 3.0}
    store, _, _ = go(tmp_path, date(2026, 12, 29), plan, splits=splits)
    ledger = Ledger(store, plan.name)
    assert store.db.execute("SELECT COUNT(*) FROM finding").fetchone()[0] == 0
    last = ledger.days()[-1]
    assert last[2] == pytest.approx(last[3], abs=0.01)
    held = {side: ledger.lines(side, last[0]) for side in (CONTROL, DESK)}
    assert held[CONTROL] == held[DESK]


def test_the_checks_cannot_see_the_answer_key(tmp_path):
    tree = ast.parse(inspect.getsource(breaks_module))
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"dataclasses", "market_desk.book"}
    store, key, _ = go(tmp_path, date(2026, 11, 20))
    tables = {row[0] for row in store.db.execute("SELECT name FROM sqlite_master")}
    assert not tables & {"error", "fixed", "effect"}
    assert key.errors(PLAN.name)


def test_a_run_that_dies_after_writing_the_key_can_be_repeated(tmp_path, monkeypatch):
    whole, whole_key, _ = go(tmp_path / "whole", date(2026, 11, 20))
    broken = open_store(tmp_path / "broken")
    market(broken, date(2026, 11, 20))
    real, calls = broken.commit, []

    def commit():
        calls.append(1)
        if len(calls) == 20:
            raise KeyboardInterrupt
        real()

    monkeypatch.setattr(broken, "commit", commit)
    with pytest.raises(KeyboardInterrupt):
        go(tmp_path / "broken", date(2026, 11, 20), store=broken, load=False)
    broken.rollback()
    _, key, _ = go(tmp_path / "broken", date(2026, 11, 20), store=broken, load=False)
    assert content(broken) == content(whole)
    for table in ("error", "fixed", "effect"):
        query = f"SELECT * FROM {table} ORDER BY 1, 2"
        assert key.db.execute(query).fetchall() == whole_key.db.execute(query).fetchall()


def test_the_book_waits_for_a_missing_price(tmp_path):
    hole = {("AMT", date(2026, 10, 8))}
    store, _, result = go(tmp_path, date(2026, 10, 9), missing=hole)
    assert result.days[-1] == "2026-10-07"
    assert "waits for 2026-10-08: no price for AMT" in result.waiting
    _, _, after = go(tmp_path, date(2026, 10, 9))
    assert after.days == ["2026-10-08", "2026-10-09"]


def test_a_changed_rule_starts_a_new_count_and_keeps_the_old_one(tmp_path):
    store, _, first = go(tmp_path, date(2026, 10, 9))
    changed = replace(PLAN, name="other")
    _, _, second = go(tmp_path, date(2026, 10, 9), changed)
    assert (first.started, second.started, second.kind) == (True, True, TRIAL)
    assert [row[0] for row in store.db.execute("SELECT name FROM book")] == [PLAN.name, "other"]


def test_the_name_of_the_count_changes_with_the_rules(tmp_path):
    for name in ("rules.toml", "portfolio.toml"):
        (tmp_path / name).write_text((CONFIG / name).read_text())
    assert load_plan(tmp_path).name == PLAN.name
    rules = tmp_path / "rules.toml"
    rules.write_text(rules.read_text().replace("close_share = 0.002", "close_share = 0.003"))
    assert load_plan(tmp_path).name != PLAN.name


def test_real_prices_need_approval_and_a_count_never_opens_in_the_past(tmp_path):
    last = date(2026, 12, 29)
    real = open_store(tmp_path, "massive")
    unapproved = replace(PLAN, portfolio={**PLAN.portfolio, "official_start": ""})
    _, _, result = go(tmp_path, last, unapproved, store=real)
    assert "not approved" in result.waiting
    approved = replace(
        PLAN, name="approved", portfolio={**PLAN.portfolio, "official_start": "2026-10-01"}
    )
    _, _, result = go(tmp_path, last, approved, store=real, load=False)
    assert (result.kind, result.days) == (OFFICIAL, ["2026-12-29"])


def test_the_answer_key_refuses_changes(tmp_path):
    _, key, _ = go(tmp_path, date(2026, 11, 20))
    with pytest.raises(Exception, match="never changed"):
        key.db.execute("UPDATE error SET number = 1")


def test_a_trial_runs_on_real_prices_until_the_official_day_and_stays_apart(tmp_path):
    """The official count opens on 9 November. Everything before it is a trial, in its own book."""
    start = date(2026, 11, 9)
    plan = replace(PLAN, portfolio={**PLAN.portfolio, "official_start": str(start)})
    store = open_store(tmp_path, "massive")
    store.remember("first_day", str(FIRST))
    _, key, result = go(tmp_path, date(2026, 11, 5), plan, store=store)
    assert (result.kind, result.official) == (TRIAL, str(start))
    trial = Ledger(store, plan.name + TRIAL_NAME)
    assert trial.days()[0][0] == str(FIRST)
    text = "\n".join(write_book(tmp_path, store, key, result).lines)
    assert "TRIAL. Nothing here counts. The official count opens on 2026-11-09" in text

    go(tmp_path, date(2026, 11, 6), plan, store=store)
    before = trial.days()
    assert before[-1][0] == "2026-11-06"
    _, key, result = go(tmp_path, date(2026, 11, 10), plan, store=store)
    assert (result.kind, result.name) == (OFFICIAL, plan.name)
    assert result.days == ["2026-11-09", "2026-11-10"] and result.started
    assert trial.days() == before
    official = Ledger(store, plan.name)
    assert official.lines(CONTROL, "2026-11-09") != trial.lines(CONTROL, "2026-11-06")
    assert not {e.id for e in key.errors(trial.name)} & {e.id for e in key.errors(official.name)}

    text = "\n".join(write_book(tmp_path, store, key, result).lines)
    assert "OFFICIAL" in text and "NEW COUNT" not in text
    rows = [line.split(",")[:3] for line in (tmp_path / "scorecard.csv").read_text().splitlines()]
    groups = {tuple(row) for row in rows[1:]}
    assert groups == {
        ("trial", "on schedule", "2"), ("trial", "caught up", "25"),
        ("official", "on schedule", "1"), ("official", "caught up", "1"),
    }  # fmt: skip


def test_a_rule_changed_during_the_official_count_opens_later_never_earlier(tmp_path):
    plan = replace(PLAN, portfolio={**PLAN.portfolio, "official_start": "2026-11-09"})
    store = open_store(tmp_path, "massive")
    store.remember("first_day", str(FIRST))
    go(tmp_path, date(2026, 11, 13), plan, when="2026-11-09T21:00", store=store)
    changed = replace(plan, name="changed")
    when = "2026-11-14T10:00"  # a Saturday, so the next count can open on Monday at the earliest
    _, _, result = go(tmp_path, date(2026, 11, 13), changed, when=when, store=store, load=False)
    assert (result.kind, result.official) == (TRIAL, "2026-11-16")

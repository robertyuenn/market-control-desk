"""The unattended run: repeatable, catches up, and never hides a bad day."""

from datetime import date

import pytest
from helpers import ONE, TWO, new_york, open_store, settings

from market_desk.daily import DailyRun, is_simple
from market_desk.errors import DeskError
from market_desk.prices import Action, Bar, Event, SampleSource
from market_desk.report import status_text

COMPANIES = [ONE, TWO]
EVENING = "2026-12-{:02}T21:00"


def run(store, source, when, companies=COMPANIES):
    return DailyRun(store, source, companies, settings(), new_york(when), None).go()


def colours(store):
    return {day: status[0] for day, status in store.day_statuses().items()}


def test_running_twice_gives_the_same_data(tmp_path):
    store = open_store(tmp_path)
    first = run(store, SampleSource(), EVENING.format(16))
    code = store.fingerprint()
    second = run(store, SampleSource(), EVENING.format(16))
    assert (first.colour, len(first.days)) == ("green", 12)
    assert (second.colour, second.days) == ("green", [])
    assert store.fingerprint() == code


def test_a_five_day_gap_ends_with_the_same_prices_as_daily_runs(tmp_path):
    daily, late = open_store(tmp_path / "daily"), open_store(tmp_path / "late")
    for day in (16, 17, 18, 21, 22, 23, 24, 28):
        run(daily, SampleSource(), EVENING.format(day))
    run(late, SampleSource(), EVENING.format(16))
    result = run(late, SampleSource(), EVENING.format(24))
    query = "SELECT symbol, day, version, close, volume FROM price ORDER BY 1, 2, 3"
    run(late, SampleSource(), EVENING.format(28))
    assert late.db.execute(query).fetchall() == daily.db.execute(query).fetchall()
    assert colours(late) == colours(daily)
    assert "2026-12-25" not in colours(late)
    assert [(str(day.day), day.timing) for day in result.days] == [
        ("2026-12-17", "caught up"),
        ("2026-12-18", "caught up"),
        ("2026-12-21", "caught up"),
        ("2026-12-22", "caught up"),
        ("2026-12-23", "caught up"),
        ("2026-12-24", "on schedule"),
    ]
    assert daily.day_statuses()["2026-12-18"][1] == "on schedule"


def test_a_missing_price_is_red_until_it_arrives(tmp_path):
    store = open_store(tmp_path)
    hole = SampleSource(missing={("TWO", date(2026, 12, 16))})
    result = run(store, hole, EVENING.format(16))
    assert result.colour == "red"
    assert result.days[-1].reasons == ["no price for TWO"]
    assert "STATUS: RED" in status_text(result, {}, store.day_statuses())
    after = run(store, SampleSource(), EVENING.format(17))
    assert after.colour == "green"
    history = store.db.execute(
        "SELECT colour, timing FROM day_status WHERE day = '2026-12-16' ORDER BY id"
    ).fetchall()
    assert history == [("red", "on schedule"), ("green", "caught up")]


def test_a_dead_source_turns_every_open_day_red(tmp_path):
    store = open_store(tmp_path)
    run(store, SampleSource(), EVENING.format(16))
    result = run(store, SampleSource(down=True), EVENING.format(18))
    assert result.colour == "red"
    assert [day.colour for day in result.days] == ["red", "red"]
    assert run(store, SampleSource(), EVENING.format(18)).colour == "green"


def test_a_corrected_close_is_kept_beside_the_old_one(tmp_path):
    store = open_store(tmp_path)
    run(store, SampleSource(), EVENING.format(16))
    old = store.prices_on("2026-12-15")["ONE"][0]
    fixed = SampleSource(changed={("ONE", date(2026, 12, 15)): 99.0})
    result = run(store, fixed, EVENING.format(17))
    assert (result.price_corrections, result.colour) == (1, "amber")
    assert store.corrections() == [("price", "ONE 2026-12-15", old, 99.0)]
    colour, timing, reasons = store.day_statuses()["2026-12-15"]
    assert (colour, timing) == ("amber", "caught up")
    assert "corrected" in reasons[0]
    code = store.fingerprint()
    run(store, fixed, EVENING.format(17))
    assert store.fingerprint() == code


def test_a_split_is_no_jump_but_the_same_fall_without_one_is(tmp_path):
    day = date(2026, 12, 16)
    split = SampleSource(splits={("ONE", day): 4.0})
    assert run(open_store(tmp_path / "a"), split, EVENING.format(16)).colour == "green"
    fallen = split._path("ONE", day)[day].close
    silent = SampleSource(changed={("ONE", day): fallen})
    result = run(open_store(tmp_path / "b"), silent, EVENING.format(16))
    assert result.colour == "amber"
    assert "ONE moved -7" in result.days[-1].reasons[0]


@pytest.mark.parametrize("close", [0.0, -5.0, float("nan"), None])
def test_an_impossible_price_is_never_stored(tmp_path, close):
    store = open_store(tmp_path)
    source = SampleSource(changed={("ONE", date(2026, 12, 16)): close})
    result = run(store, source, EVENING.format(16))
    assert result.colour == "red"
    assert "ONE" not in store.prices_on("2026-12-16")


def test_a_price_on_a_holiday_is_a_problem(tmp_path):
    source = SampleSource()
    real = source.bars
    source.bars = lambda *a: [*real(*a), Bar("ONE", date(2026, 12, 25), 10.0, 1.0)]
    result = run(open_store(tmp_path), source, EVENING.format(28))
    assert result.colour == "red"
    assert "market was closed" in result.problems[0]


def test_before_the_close_only_the_day_before_is_done(tmp_path):
    result = run(open_store(tmp_path), SampleSource(), "2026-12-16T15:00")
    assert result.target == date(2026, 12, 15)


def test_a_company_listed_later_is_not_missing_before(tmp_path):
    from dataclasses import replace

    new = replace(TWO, price_from="2026-12-10")
    early = {("TWO", date(2026, 12, day)) for day in range(1, 10)}
    result = run(open_store(tmp_path), SampleSource(missing=early), EVENING.format(16), [ONE, new])
    assert result.colour == "green"


def test_a_run_that_died_is_reported_by_the_next_one(tmp_path):
    store = open_store(tmp_path)
    store.log("dead-run", "", "start")
    assert run(store, SampleSource(), EVENING.format(16)).unfinished == ["dead-run"]
    assert run(store, SampleSource(), EVENING.format(16)).unfinished == []


def test_a_day_that_is_not_out_yet_waits_and_then_turns_red(tmp_path):
    store, late = open_store(tmp_path), SampleSource(late=date(2026, 12, 16))
    result = run(store, late, EVENING.format(16))
    assert (result.colour, bool(result.not_ready)) == ("amber", True)
    assert "2026-12-16" not in colours(store) and colours(store)["2026-12-15"] == "green"
    assert "NOT READY YET" in status_text(result, {}, store.day_statuses())
    assert run(store, late, "2026-12-17T10:00").colour == "red"  # the market has opened again
    assert run(store, SampleSource(), EVENING.format(17)).colour == "green"
    assert colours(store)["2026-12-16"] == "green"


def test_a_long_first_load_keeps_what_it_has(tmp_path):
    """Five days at a time: if the source fails half way, the next run goes on from there."""
    store, source, asked = open_store(tmp_path), SampleSource(batch_days=5), []
    real = source.bars

    def bars(symbols, days):
        asked.append(days)
        if len(asked) == 2:
            raise DeskError("the line went dead.")
        return real(symbols, days)

    source.bars = bars
    assert run(store, source, EVENING.format(16)).colour == "red"
    assert list(colours(store).values()).count("green") == 5
    asked.append([])
    assert run(store, source, EVENING.format(16)).colour == "green"
    assert asked[3][0] == date(2026, 12, 8)  # not from the start again


def test_the_first_day_stays_the_same_when_the_plan_moves_on(tmp_path):
    store, source = open_store(tmp_path), SampleSource()
    run(store, source, EVENING.format(16))
    source.earliest = lambda: date(2026, 12, 10)
    result = run(store, source, EVENING.format(17))
    assert (result.colour, len(result.days)) == ("green", 1)


def test_an_odd_split_is_not_used_and_turns_the_day_red(tmp_path):
    """Massive listed two spin-offs as splits of 1.061 and 1.323."""
    store = open_store(tmp_path)
    source = SampleSource(splits={("ONE", date(2026, 12, 15)): 1.061})
    result = run(store, source, EVENING.format(16))
    assert result.colour == "red" and "events.csv" in result.problems[0]
    assert store.actions("split") == {}
    assert [is_simple(x) for x in (3, 1.5, 0.1, 1.05, 25, 1.061, 1.323)] == [True] * 5 + [False] * 2


def test_an_event_added_to_the_list_later_corrects_an_old_day(tmp_path):
    """The first real load had stored a false split before the list existed."""
    store, source, day = open_store(tmp_path), SampleSource(), date(2026, 6, 15)
    store.remember("first_day", "2026-06-01")
    run(store, source, EVENING.format(15))
    store.save_action("ONE", str(day), "split", 1.323, "test")
    asked = []

    def actions(symbols, first, last):
        asked.append(first)
        found = [Action("ONE", day, "split", 1.0), Action("ONE", day, "spinoff", 5.0)]
        return found if first <= day else []

    source.actions = actions
    source.known = [
        Event("ONE", day, 1.0, "CHILD", 0.5),
        Event("ONE", date(2020, 1, 2), 2.0, "", 0.0),  # older than the prices: never asked for
    ]
    run(store, source, EVENING.format(16))
    assert store.actions("split")["ONE", str(day)] == 1.0
    assert store.actions("spinoff")["ONE", str(day)] == 5.0
    run(store, source, EVENING.format(17))
    assert asked[0] == day and asked[1] > day  # once it is right, it is not asked for again


def test_a_spin_off_is_taken_into_account_before_a_move_is_called_large(tmp_path):
    store = open_store(tmp_path)
    source = SampleSource()
    run(store, source, EVENING.format(15))
    close = store.prices_on("2026-12-15")["ONE"][0]
    store.save_action("ONE", "2026-12-16", "spinoff", close / 2, "test")
    result = run(store, source, EVENING.format(16))
    assert "ONE moved +5" in result.days[-1].reasons[0]  # no real fall, so half of it is too much

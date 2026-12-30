"""One whole day with prices and SEC data together, on invented answers."""

import csv

from helpers import ONE, TWO, new_york, open_store, settings
from test_sec_load import FakeSec

from market_desk.daily import DailyRun
from market_desk.errors import SourceBlocked
from market_desk.prices import SampleSource
from market_desk.report import CompanyReport, status_text, write_tables
from market_desk.sec_client import SecClient
from market_desk.settings import load_concepts

EVENING = new_york("2026-12-16T21:00")


def whole_day(folder, get):
    store = open_store(folder)
    client = SecClient(folder / "cache", get, gap=0)
    run = DailyRun(store, SampleSource(), [ONE, TWO], settings(), EVENING, client, {"Assets"})
    result = run.go()
    reports = [
        CompanyReport(store, one, load_concepts(), settings(), EVENING.date()) for one in (ONE, TWO)
    ]
    flags = write_tables(folder / "out", reports)
    return store, result, status_text(result, flags, store.day_statuses())


def test_twice_the_same_and_every_figure_has_its_source(tmp_path):
    sec = FakeSec()
    sec.add(1, "a-1", "2026-09-30", 100_000_000)
    sec.add(2, "b-1", "2026-09-30", 200_000_000, under="nobody")
    store, result, text = whole_day(tmp_path, sec.get)
    first = {path.name: path.read_text() for path in (tmp_path / "out").iterdir()}
    code = store.fingerprint()
    assert result.colour == "green"
    assert "SAMPLE PRICES" in text and "waiting  TWO" in text

    store, _, _ = whole_day(tmp_path, sec.get)
    assert store.fingerprint() == code
    assert {path.name: path.read_text() for path in (tmp_path / "out").iterdir()} == first

    with (tmp_path / "out" / "figures.csv").open() as file:
        rows = list(csv.DictReader(file))
    assert any(row["value"] for row in rows)
    for row in rows:
        assert ("a-1" in row["sources"]) if row["value"] else row["note"]


def test_an_8k_about_a_split_or_spin_off_turns_the_day_amber(tmp_path):
    sec, store = FakeSec(), open_store(tmp_path)
    cache = SecClient(tmp_path / "cache", sec.get, gap=0)

    def evening(day, client=cache):
        when = new_york(f"2026-12-{day}T21:00")
        source, both, tags = SampleSource(), [ONE, TWO], {"Assets"}
        return DailyRun(store, source, both, settings(), when, client, tags, watch=("ONE",)).go()

    def file(cik, accn, day, items):
        sec.add(cik, accn, day, 0, form="8-K", under="nobody")
        sec.items[accn] = items

    file(1, "0-old", "2026-12-04", "2.02,9.01")  # results: no alert
    file(1, "0-sale", "2026-12-05", "2.01,9.01")  # a Saturday, so Monday is the day to look
    file(2, "0-other", "2026-12-07", "3.03")  # not held
    evening(15)
    statuses = store.day_statuses()
    assert [day for day, status in statuses.items() if status[0] == "amber"] == ["2026-12-07"]
    assert "ONE filed an 8-K on 2026-12-05 with item 2.01" in statuses["2026-12-07"][2][0]

    # The SEC part was left out on the evening itself: the next full run still raises it, once.
    file(1, "0-new", "2026-12-16", "3.03,5.03")
    assert evening(16, client=None).colour == "green"
    assert evening(17).colour == "amber"
    assert evening(18).colour == "green"
    assert len(store.day_statuses()["2026-12-16"][2]) == 1

    # No alert for an event that is already held.
    store.save_action("ONE", "2026-12-21", "split", 2.0, "test")
    file(1, "0-known", "2026-12-18", "3.03,5.03")
    evening(21)
    assert "0-known" not in str(store.day_statuses())


def test_a_blocked_sec_makes_the_day_red_and_prices_are_still_saved(tmp_path):
    def refuse(url):
        raise SourceBlocked("data.sec.gov refused the request (HTTP 403).")

    store, result, text = whole_day(tmp_path, refuse)
    assert text.startswith("STATUS: RED")
    assert "refused" in text
    assert store.day_statuses()["2026-12-16"][0] == "red"
    assert len(store.prices_on("2026-12-16")) == 2

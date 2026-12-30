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

EVENING = new_york("2026-12-16T19:00")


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


def test_a_blocked_sec_makes_the_day_red_and_prices_are_still_saved(tmp_path):
    def refuse(url):
        raise SourceBlocked("data.sec.gov refused the request (HTTP 403).")

    store, result, text = whole_day(tmp_path, refuse)
    assert text.startswith("STATUS: RED")
    assert "refused" in text
    assert store.day_statuses()["2026-12-16"][0] == "red"
    assert len(store.prices_on("2026-12-16")) == 2

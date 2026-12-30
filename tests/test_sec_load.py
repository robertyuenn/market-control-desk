"""Loading SEC data: only what changed, honest about what is not there yet."""

import json

import pytest
from helpers import ONE, TWO, open_store

from market_desk.errors import SourceBlocked
from market_desk.sec_client import SecClient
from market_desk.sec_load import refresh


class FakeSec:
    """Answers like data.sec.gov, from two dictionaries."""

    def __init__(self):
        self.filings = {1: [], 2: []}
        self.facts = {1: [], 2: [], 22: []}
        self.items = {}
        self.asked = []

    def add(self, cik, accn, end, value, form="10-Q", under=None):
        self.filings[cik].insert(0, (accn, form, end, end, "doc.htm"))
        if under != "nobody":
            row = {"end": end, "val": value, "accn": accn, "form": form, "filed": end}
            self.facts[under or cik].append(row)

    def get(self, url):
        self.asked.append(url)
        cik = int(url.split("CIK")[1][:10])
        if "submissions" in url:
            names = ("accessionNumber", "form", "filingDate", "reportDate", "primaryDocument")
            columns = zip(*self.filings[cik], strict=True) if self.filings[cik] else [[]] * 5
            recent = dict(zip(names, map(list, columns), strict=True))
            recent["items"] = [self.items.get(accn, "") for accn in recent["accessionNumber"]]
            ticker = {1: "ONE", 2: "TWO"}[cik]
            return json.dumps({"tickers": [ticker], "filings": {"recent": recent}}).encode()
        units = {"USD": self.facts[cik]}
        return json.dumps({"facts": {"us-gaap": {"Assets": {"units": units}}}}).encode()


@pytest.fixture
def desk(tmp_path):
    sec, store = FakeSec(), open_store(tmp_path)
    client = SecClient(tmp_path / "cache", sec.get, gap=0)

    def go(companies=(ONE,), tags=("Assets",)):
        sec.asked.clear()
        return refresh(store, client, list(companies), set(tags), "2018-01-01", "r")

    return sec, store, go


def test_numbers_are_downloaded_only_after_a_new_report(desk):
    sec, store, go = desk
    sec.add(1, "a-1", "2026-03-31", 100)
    assert go().new_filings == []  # the first load is history, not news
    code = store.fingerprint()
    go()
    assert len(sec.asked) == 1 and store.fingerprint() == code
    sec.add(1, "a-2", "2026-06-30", 110)
    assert [filing[0] for _, filing in go().new_filings] == ["a-2"]
    assert len(sec.asked) == 2


def test_a_report_without_numbers_is_waiting_and_asked_for_again(desk):
    sec, store, go = desk
    sec.add(1, "a-1", "2026-03-31", 100)
    go()
    sec.add(1, "a-2", "2026-06-30", 110, under="nobody")
    assert go().waiting[0][0] == "ONE"
    assert go().waiting  # still waiting, and still asking
    sec.facts[1].append(
        {"end": "2026-06-30", "val": 110, "accn": "a-2", "form": "10-Q", "filed": "2026-08-01"}
    )
    assert go().waiting == []
    assert len(store.facts(1)) == 2


def test_a_partner_gives_only_numbers_from_the_joint_report(desk):
    sec, store, go = desk
    sec.add(2, "a-1", "2026-03-31", 100)
    sec.add(2, "a-2", "2026-06-30", 110, under=22)
    sec.facts[22].append(
        {"end": "2026-06-30", "val": 999, "accn": "own", "form": "10-Q", "filed": "2026-08-01"}
    )
    assert go([TWO]).waiting == []
    assert sorted(row[5] for row in store.facts(2)) == [100, 110]


def test_a_wrong_company_number_is_an_error(desk):
    from dataclasses import replace

    sec, _, go = desk
    sec.add(1, "a-1", "2026-03-31", 100)
    news = go([replace(ONE, ticker="OTHER")])
    assert "does not list OTHER" in news.errors[0]


def test_new_tag_rules_reread_the_copy_on_disk(desk):
    sec, _, go = desk
    sec.add(1, "a-1", "2026-03-31", 100)
    go()
    assert go(tags=("Assets", "Liabilities")).refreshed == ["ONE"]
    assert len(sec.asked) == 1  # the filing list only; the numbers came from disk


def test_a_refusal_stops_everything(tmp_path):
    def refuse(url):
        raise SourceBlocked("refused")

    client = SecClient(tmp_path, refuse, gap=0)
    with pytest.raises(SourceBlocked):
        refresh(open_store(tmp_path), client, [ONE], {"Assets"}, "2018-01-01", "r")

"""The month-end report: it adds up, says SAMPLE, and leaves the commentary to a person."""

import csv
from datetime import date, timedelta

import pytest
from test_portfolio import go

from market_desk.book import Ledger
from market_desk.book_report import write_book
from market_desk.errors import DeskError
from market_desk.month_end import last_full_month, read_month
from market_desk.month_pdf import write_pdf
from market_desk.report import write_table


@pytest.fixture
def done(tmp_path):
    store, key, book = go(tmp_path, date(2026, 11, 20))
    write_book(tmp_path, store, key, book)
    write_table(
        tmp_path / "coverage.csv",
        ["ticker", "filed", "missing", "flag_types"],
        [["AMT", "2026-10-27", 1, "jump"], ["CCI", "2026-11-04", 0, ""]],
    )
    day, statuses = date(2026, 10, 1), {}
    while day < date(2026, 11, 21):
        statuses[str(day)] = ("green", "on schedule", [])
        day += timedelta(days=1)
    statuses["2026-10-05"] = ("amber", "on schedule", ["A <close> moved a lot"])
    return tmp_path, Ledger(store, book.name), statuses


def test_the_month_is_the_sum_of_its_days(done):
    folder, ledger, statuses = done
    month = read_month(folder, ledger, statuses, last_full_month(folder))
    with (folder / "daily_pnl.csv").open() as file:
        rows = [row for row in csv.DictReader(file) if row["day"].startswith("2026-10")]
    assert month.month == "2026-10" and len(month.days) == len(rows)
    assert month.pnl == pytest.approx(sum(float(row["control_usd"]) for row in rows))
    assert month.opening + month.pnl == pytest.approx(month.closing, abs=0.5)
    assert sum(usd for *_, usd in month.reasons) == pytest.approx(month.difference, abs=0.5)
    assert [day for day, *_ in month.not_green] == ["2026-10-05"]
    assert [row["ticker"] for row in month.filed] == ["AMT"]


def test_breaks_open_at_the_end_of_the_month_are_those_of_that_day(done):
    folder, ledger, statuses = done
    for name in ("2026-10", "2026-11"):
        month = read_month(folder, ledger, statuses, name)
        last = month.days[-1]["day"]
        with (folder / "breaks.csv").open() as file:
            spans = [
                row for row in csv.DictReader(file)
                if row["first_seen"] <= last <= row["last_seen"] and row["check"] != "9"
            ]  # fmt: skip
        assert set(month.open_at_end) == {(row["name"], row["item"]) for row in spans}


def test_a_table_that_does_not_add_up_stops_the_report(done):
    folder, ledger, statuses = done
    path = folder / "differences.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join([*lines, "2026-10-30,new,Invented,X,0,9999,9999"]))
    with pytest.raises(DeskError, match="does not add up"):
        read_month(folder, ledger, statuses, "2026-10")


def test_the_pdf_is_written_and_is_the_same_every_time(done):
    folder, ledger, statuses = done
    month = read_month(folder, ledger, statuses, "2026-10")
    write_pdf(folder / "a.pdf", month, "sample")
    write_pdf(folder / "b.pdf", month, "sample")
    content = (folder / "a.pdf").read_bytes()
    assert content.startswith(b"%PDF") and content == (folder / "b.pdf").read_bytes()

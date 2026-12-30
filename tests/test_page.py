"""The local page: the same numbers as the tables, safe text, and never falsely green."""

import csv
import re
from dataclasses import replace
from datetime import date

import pytest
from helpers import new_york
from test_portfolio import NAMES_HELD, PLAN, go

from market_desk.affo import LINK_STARTS
from market_desk.book_report import write_book
from market_desk.daily import AMBER, GREEN, RED, RunResult
from market_desk.errors import DeskError
from market_desk.page import _chart, write_failed_page, write_page
from market_desk.report import console_text
from market_desk.settings import load_companies
from run_daily import safe_error

LAST = date(2026, 11, 20)


@pytest.fixture
def page(tmp_path):
    store, key, book = go(tmp_path, LAST)
    write_book(tmp_path, store, key, book)
    result = RunResult("r", new_york("2026-11-20T21:00"), "sample", LAST)

    def build(statuses=None, waiting="", **changes):
        shown = replace(result, **changes)
        write_page(tmp_path, shown, load_companies(), statuses or {}, waiting)
        return (tmp_path / "desk.html").read_text()

    build.folder = tmp_path
    return build


def test_the_page_shows_the_numbers_of_the_tables(page):
    text = page()
    with (page.folder / "daily_pnl.csv").open() as file:
        last = list(csv.DictReader(file))[-1]
    for name in ("control_usd", "desk_reported_usd", "difference_usd"):
        assert f"<b>{round(float(last[name])):+,}</b>" in text
    assert text.count('class="hit"') == 2 * 37  # every day in both charts
    assert "trial, nothing here counts" in text


def test_it_loads_nothing_from_the_internet_and_gives_no_rating(page):
    text = page()
    links = re.findall(r'(?:src|href)="([^"]*)"', text)
    assert links and all(x.startswith(("#", "https://www.sec.gov/", *LINK_STARTS)) for x in links)
    assert "@import" not in text and "url(" not in text and "fetch(" not in text
    assert not re.search(r"\b(buy|sell|hold|target price|undervalued|outperform)\b", text, re.I)


def test_the_run_and_the_open_breaks_are_two_things(page):
    text = page()
    with (page.folder / "breaks.csv").open() as file:
        count = sum(row["status"] == "open" for row in csv.DictReader(file))
    assert count and "Run: green. The run completed" in text
    assert f"Breaks: {count} open break" in text and "nothing to do" not in text


def test_the_reasons_shown_add_up_to_the_difference_shown(page):
    part = page().split('id="difference"')[1].split("</table>")[0]
    rows = [row.split("<td class=n>")[-1].split("<")[0] for row in part.split("<tr>")[2:-1]]
    total = float(part.split("<b>")[-1].split("<")[0].replace(",", ""))
    assert len(rows) > 2
    assert sum(float(row.replace(",", "")) for row in rows) == pytest.approx(total, abs=0.03)


def test_the_screen_shows_no_amount_on_real_prices():
    result = RunResult("r", new_york("2026-11-20T21:00"), "massive", LAST)
    result.problems.append("ONE close corrected from 123.45 to 543.21")
    text = console_text(result, 2, -0.000123)
    assert "2 open breaks to clear" in text and "-0.012%" in text
    assert not re.search(r"USD|123|543", text)
    shown = safe_error(DeskError("USD 1,234.56 is left over"), "massive")
    assert "1,234" not in shown and "is left over" in shown
    assert "77.7" not in safe_error(ValueError("77.7"), "massive")


def test_sample_and_real_pages_cannot_be_confused(page):
    assert "SAMPLE PRICES" in page() and "PRIVATE" not in page()
    real = page(source="massive")
    assert "PRIVATE" in real and "Do not publish" in real and "SAMPLE" not in real


def test_text_from_outside_cannot_become_part_of_the_page(page):
    bad = "<script>alert(1)</script>"
    text = page({"2026-11-20": (RED, "on schedule", [bad])}, bad, problems=[bad], not_ready=bad)
    assert bad not in text and text.count("&lt;script&gt;alert(1)") == 4


def test_red_days_stay_and_old_amber_days_go(page):
    days = {f"2026-10-{day:02}": (GREEN, "on schedule", []) for day in range(5, 25)}
    days["2026-10-05"] = (AMBER, "on schedule", ["old warning"])
    days["2026-10-06"] = (RED, "on schedule", ["old error"])
    days["2026-10-24"] = (AMBER, "on schedule", ["new warning"])
    text = page(days)
    assert "old error" in text and "new warning" in text and "old warning" not in text


def test_a_run_that_stopped_replaces_a_green_page(page):
    assert "Run: green. The run completed" in page()
    write_failed_page(page.folder, "sample", "2026-11-20T21:00-0500", "No <key>")
    text = (page.folder / "desk.html").read_text()
    assert "Run: red" in text and "No &lt;key&gt;" in text and "green" not in text


def test_a_book_that_has_not_opened_says_why(tmp_path):
    result = RunResult("r", new_york("2026-11-20T21:00"), "massive", LAST)
    write_page(tmp_path, result, load_companies(), {}, "Waits for approval.")
    text = (tmp_path / "desk.html").read_text()
    assert "Waits for approval." in text and "No SEC figures are held yet" in text


@pytest.mark.parametrize("values", [[0], [0.4, -0.2], [5, 7], [-3, -9], [1e6, -2e5, 12]])
def test_the_chart_holds_every_column_inside_its_frame(values):
    days = [{"day": f"2026-12-{at + 1:02}", "x": str(value)} for at, value in enumerate(values)]
    text = _chart(days, "x", "pnl")
    ends = [float(number) for number in re.findall(r"M[\d.]+ ([\d.]+)V", text)]
    ends += [float(number) for number in re.findall(r"V([\d.]+)a", text)]
    assert all(9.9 <= end <= 192.1 for end in ends)
    assert len(re.findall("<path", text)) == len(values)


def test_the_portfolio_names_are_all_followed():
    assert set(NAMES_HELD) <= {one.ticker for one in load_companies()}
    assert PLAN.portfolio["official_start"] == "2027-01-11"


def test_affo_is_shown_with_a_link_and_is_not_called_checked_twice(page):
    text = page()
    affo = text.split("<h3>AFFO</h3>")[1].split("</table>")[0]
    assert "Read once, by an AI assistant. Not yet read twice." in affo
    assert affo.count("<a href=") == 10 and "NO</b>" not in affo and "nasdaq.com" in affo

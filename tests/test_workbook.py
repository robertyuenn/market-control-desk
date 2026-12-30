"""The valuation workbook: linked facts, formulas, blank assumptions, no view."""

import re

import pytest
from openpyxl import load_workbook

from market_desk.affo import load_items
from market_desk.errors import DeskError
from market_desk.workbook import write_workbook

NAMES = ("AMT", "CCI", "SBAC", "EQIX", "DLR")
QUARTERS = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
YELLOW = "00FFFF00"


@pytest.fixture
def path(tmp_path):
    write(tmp_path / "v.xlsx")
    return tmp_path / "v.xlsx"


def write(path):
    link = "https://www.sec.gov/Archives/edgar/data/1/2/3-index.htm"
    revenue = [(name, end, 1e9, link) for name in NAMES for end in QUARTERS]
    write_workbook(path, load_items("affo"), load_items("valuation"), revenue)


def yellow(sheet):
    return [cell for row in sheet for cell in row if cell.fill.fgColor.rgb == YELLOW]


def test_every_assumption_is_blank_and_every_figure_has_a_link(path):
    book = load_workbook(path)
    cells = yellow(book["Assumptions"])
    assert len(cells) == len(NAMES) * (3 * 3 + 6 + 9)  # by scenario, by company, reasons
    assert all(cell.value is None for cell in cells)
    for row in book["Sources"].iter_rows(min_row=5):
        assert row[3].value is not None and row[7].value.startswith("https://"), row[2].value


def test_results_are_formulas_that_wait_for_the_assumptions(path):
    sheet = load_workbook(path)["Valuation"]
    results = [c for row in sheet["B4:D62"] for c in row if c.value and "AFFO" not in str(c.value)]
    results = [cell for cell in results if cell.value not in ("Low", "Middle", "High")]
    assert len(results) == len(NAMES) * (9 * 3 + 1)
    assert all(str(cell.value).startswith("=IF(") for cell in results)


def test_a_workbook_that_somebody_began_to_fill_in_is_not_replaced(path):
    write(path)  # still blank, so this is allowed
    book = load_workbook(path)
    yellow(book["Assumptions"])[0].value = 0.01
    book.save(path)
    with pytest.raises(DeskError, match="not replaced"):
        write(path)


def test_it_gives_no_view(path):
    words = " ".join(
        str(c.value) for sheet in load_workbook(path) for row in sheet for c in row if c.value
    )
    assert not re.search(r"\b(buy|sell|undervalued|overvalued|outperform|cheap)\b", words, re.I)

"""AFFO copied from the companies' releases: every figure linked, and the sums fit."""

from dataclasses import replace

import pytest

from market_desk.affo import check_totals, load_items, one
from market_desk.settings import load_companies

ITEMS = load_items("affo")
RESEARCH = [company.ticker for company in load_companies() if company.layer == "research"]


def test_every_company_has_lines_and_every_sum_fits_the_printed_total():
    checks = check_totals(ITEMS)
    assert {check.ticker for check in checks if check.total == "affo"} == set(RESEARCH)
    assert [check for check in checks if not check.fits] == []


def test_a_wrong_line_is_noticed():
    wrong = [
        replace(item, printed=item.printed * 1.5) if item.line == "Core Funds From Operations"
        else item for item in ITEMS
    ]  # fmt: skip
    assert [check.fits for check in check_totals(wrong) if check.ticker == "DLR"].count(False) == 2


@pytest.mark.parametrize("ticker", RESEARCH)
def test_affo_divided_by_shares_is_the_printed_amount_per_share(ticker):
    per_share = one(ITEMS, ticker, "affo").value / one(ITEMS, ticker, "shares").value
    assert per_share == pytest.approx(one(ITEMS, ticker, "per_share").printed, abs=0.0051)


def test_nothing_is_called_read_twice_until_somebody_has():
    assert all(not item.second_reader for item in [*ITEMS, *load_items("valuation")])

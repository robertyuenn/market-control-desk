"""Each check passes on good numbers, flags bad ones, and says when it cannot tell."""

from datetime import date

import pytest
from helpers import M, fact, filings, year_of

from market_desk.settings import load_settings
from market_desk.statement_checks import CASH, CHANGE, FX, StatementChecks

END = "2025-12-31"


def answers(facts, check, today=date(2026, 1, 15), waiting=None):
    checks = StatementChecks("ONE", filings(facts), load_settings()["checks"], date(2023, 1, 1))
    return [one for one in checks.run(today, waiting) if one.check == check]


def sheet(**amounts):
    """One balance sheet, in millions."""
    names = {
        "assets": "Assets",
        "total": "LiabilitiesAndStockholdersEquity",
        "liabilities": "Liabilities",
        "equity": "StockholdersEquity",
        "minority": "MinorityInterest",
        "redeemable": "RedeemableNoncontrollingInterestEquityCarryingAmount",
        "cash": "CashAndCashEquivalentsAtCarryingValue",
        "restricted": "RestrictedCash",
        "closing": CASH,
    }
    return [
        fact(names[name], None, END, amount * M, "k", "10-K") for name, amount in amounts.items()
    ]


def test_the_balance_sheet_counts_minority_and_temporary_equity():
    good = sheet(assets=5000, liabilities=3000, equity=1700, minority=200, redeemable=100)
    assert answers(good, "balance")[0].status == "pass"
    bad = sheet(assets=5000, liabilities=3000, equity=1700, minority=200)
    result = answers(bad, "balance")[0]
    assert (result.status, result.difference) == ("flag", 100 * M)


def test_worked_out_liabilities_do_not_prove_the_balance():
    """SBA tags no liabilities. Assets less equity would always agree, so it proves nothing."""
    result = answers(sheet(assets=5000, total=5000, equity=1700), "balance")[0]
    assert result.status == "not testable"


def cash_book(change=50, fx=-5, opening=100):
    flows = {
        "NetCashProvidedByUsedInOperatingActivities": 300,
        "NetCashProvidedByUsedInInvestingActivities": -200,
        "NetCashProvidedByUsedInFinancingActivities": -45,
        CHANGE: change,
        FX[0]: fx,
    }
    return [
        *sheet(assets=5000, closing=150, cash=150),
        fact(CASH, None, "2024-12-31", opening * M, "k", "10-K"),
        *[fact(tag, "2025-01-01", END, n * M, "k", "10-K") for tag, n in flows.items()],
    ]


def test_cash_rolls_forward_and_its_parts_add_up():
    assert answers(cash_book(), "cash_roll")[0].status == "pass"
    assert answers(cash_book(), "cash_parts")[0].status == "pass"
    assert answers(cash_book(opening=90), "cash_roll")[0].difference == 10 * M
    assert answers(cash_book(fx=5), "cash_parts")[0].status == "flag"


@pytest.mark.parametrize(
    ("amounts", "status"),
    [
        ({"closing": 150, "cash": 150}, "pass"),
        ({"closing": 150, "cash": 140, "restricted": 10}, "pass"),
        ({"closing": 150, "cash": 120, "restricted": 10}, "not testable"),
        ({"closing": 150, "cash": 180}, "flag"),
    ],
)
def test_cash_agrees_between_the_statements(amounts, status):
    facts = sheet(assets=5000, **amounts)
    assert answers(facts, "cash_to_balance_sheet")[0].status == status


def test_printed_quarters_must_add_to_the_year_to_date():
    assert [one.status for one in answers(year_of(), "quarters_add")][:2] != ["flag", "flag"]
    wrong = [
        fact("Revenues", "2025-04-01", "2025-06-30", 90 * M, "2025-2")
        if one.tag == "Revenues" and str(one.start) == "2025-04-01"
        else one
        for one in year_of()
    ]
    flags = [one for one in answers(wrong, "quarters_add") if one.status == "flag"]
    assert [(str(one.end), one.difference) for one in flags] == [("2025-06-30", 20 * M)]


def test_a_large_change_from_last_year_is_flagged():
    facts = year_of(first=2024) + year_of(amounts=(200, 200, 200, 200))
    assert {one.status for one in answers(facts, "jump") if "revenue" in one.detail} == {"flag"}


def test_a_late_report_is_stale_unless_it_is_waiting():
    late = date(2026, 6, 30)
    assert answers(year_of(), "stale", late)[0].status == "flag"
    assert answers(year_of(), "stale", late, "10-Q filed")[0].status == "pass"
    assert answers(year_of(), "waiting", late, "10-Q filed")[0].status == "flag"


def test_a_new_tag_is_flagged_once():
    other = "RevenueFromContractWithCustomerExcludingAssessedTax"
    facts = year_of(first=2024) + year_of(other)
    flags = [one for one in answers(facts, "tag_change") if one.status == "flag"]
    assert [str(one.end) for one in flags] == ["2025-03-31"]


def test_one_quarter_of_cash_flow_is_something_to_explain_for_the_deep_names():
    tag = "NetCashProvidedByUsedInOperatingActivities"
    facts = [
        *year_of(tag, 2024, (700, 700, 714, 700), printed=False),
        *year_of(tag, 2025, (720, 710, 56, 700), printed=False),
    ]
    checks = StatementChecks(
        "ONE", filings(facts), load_settings()["checks"], date(2023, 1, 1), deep=True
    )
    found = [one for one in checks.run(date(2026, 1, 15)) if one.check == "to_explain"]
    assert [one.status for one in found] == ["pass", "pass", "flag", "pass"]
    assert "56m against 714m a year earlier (-92%)" in found[2].detail
    assert answers(facts, "to_explain") == []

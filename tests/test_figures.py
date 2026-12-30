"""How a figure is picked, worked out, or declared missing. Amounts are invented."""

import pytest
from helpers import M, fact, filings, year_of


def test_the_fourth_quarter_is_the_year_less_nine_months():
    book = filings(year_of())
    figure = book.quarter("revenue", book.years[0], 4)
    assert (figure.value, figure.how) == (140 * M, "worked out")
    assert [source.accn for source in figure.sources] == ["2025-4", "2025-3"]


def test_a_printed_quarter_is_used_before_a_worked_out_one():
    book = filings(year_of())
    assert book.quarter("revenue", book.years[0], 2).how == "reported"
    book = filings(year_of("NetCashProvidedByUsedInOperatingActivities", printed=False))
    quarter = book.quarter("cash_from_operations", book.years[0], 2)
    assert (quarter.value, quarter.how) == (110 * M, "worked out")


def test_a_tag_that_is_only_part_of_revenue_is_never_used():
    """The American Tower trap: the contract revenue tag covers a small part of revenue."""
    part = "RevenueFromContractWithCustomerExcludingAssessedTax"
    facts = year_of() + [
        one for one in year_of(part, amounts=(8, 8, 8, 8)) if one.tag == part
    ]  # fmt: skip
    book = filings(facts)
    year = book.years[0]
    assert book.year_to_date("revenue", year, year.annual).value == 470 * M
    book = filings([one for one in facts if one.tag != "Revenues" or one.accn != "2025-4"])
    figure = book.year_to_date("revenue", book.years[0], book.years[0].annual)
    assert figure.value is None
    assert "just a part" in figure.note


def test_an_old_tagging_slip_does_not_block_a_tag_for_ever():
    part = "RevenueFromContractWithCustomerExcludingAssessedTax"
    old = [
        fact("Assets", None, "2018-12-31", M, "old", "10-K"),
        fact("Revenues", "2018-01-01", "2018-12-31", 999 * M, "old", "10-K"),
        fact(part, "2018-01-01", "2018-12-31", 1 * M, "old", "10-K"),
    ]
    book = filings(old + year_of(part))
    assert book.year_to_date("revenue", book.years[-1], book.reports[-1]).value == 470 * M


def test_a_tag_change_inside_a_year_gives_no_fourth_quarter():
    new = "RevenueFromContractWithCustomerExcludingAssessedTax"
    late = [one for one in year_of(new) if one.accn == "2025-4" and one.tag == new]
    early = [one for one in year_of() if one.accn != "2025-4" or one.tag == "Assets"]
    book = filings(early + late)
    figure = book.quarter("revenue", book.years[0], 4)
    assert figure.value is None and "tag changed" in figure.note


def test_two_tags_for_one_amount_let_the_quarter_be_worked_out():
    other = "RevenueFromContractWithCustomerExcludingAssessedTax"
    annual_twin = [one for one in year_of() if one.accn == "2025-4" and one.tag == "Revenues"]
    book = filings(year_of(other) + annual_twin)
    assert book.quarter("revenue", book.years[0], 4).value == 140 * M


def test_a_change_of_basis_inside_the_year_gives_no_quarter():
    """After a spin-off the 10-K leaves the sold business out, but the 10-Qs still had it."""
    restated = fact("Revenues", "2024-01-01", "2024-12-31", 300 * M, "2025-4", "10-K", "2025-12-31")
    book = filings(year_of(first=2024) + year_of() + [restated])
    figure = book.quarter("revenue", book.years[1], 4)
    assert figure.value is None and "bases differ" in figure.note
    assert book.quarter("revenue", book.years[0], 4).value == 140 * M
    first = book.year_to_date("revenue", book.years[0], book.years[0].annual)
    assert (first.value, first.restated) == (470 * M, 300 * M)


@pytest.mark.parametrize(("later", "restated"), [(470_100_000, None), (469_000_000, 469_000_000.0)])
def test_new_rounding_is_not_a_restatement(later, restated):
    first = [
        fact("Assets", None, "2025-12-31", M, "a", "10-K"),
        fact("Revenues", "2025-01-01", "2025-12-31", 470_123_000, "a", "10-K"),
        fact("Revenues", "2025-01-01", "2025-12-31", later, "b", "10-K", "2027-02-01"),
    ]
    book = filings(first)
    figure = book.year_to_date("revenue", book.years[0], book.years[0].annual)
    assert figure.restated == restated


def test_net_income_of_shareholders_leaves_out_the_minority():
    """American Tower stopped tagging NetIncomeLoss, so it is total less the minority share."""
    facts = [
        *year_of("ProfitLoss"),
        fact("NetIncomeLossAttributableToNoncontrollingInterest", "2025-01-01", "2025-12-31",
             20 * M, "2025-4", "10-K"),
    ]  # fmt: skip
    book = filings(facts)
    figure = book.year_to_date("net_income_parent", book.years[0], book.years[0].annual)
    assert (figure.value, figure.how) == (450 * M, "worked out")
    assert len(figure.sources) == 2


def test_total_income_is_not_guessed_when_a_minority_exists():
    facts = [
        *year_of("NetIncomeLoss"),
        fact("MinorityInterest", None, "2025-12-31", 5 * M, "2025-4", "10-K"),
    ]
    book = filings(facts)
    assert book.year_to_date("net_income_total", book.years[0], book.reports[-1]).value is None


def test_per_share_quarters_are_never_subtracted():
    facts = [
        fact(one.tag, one.start and str(one.start), str(one.end), one.value, one.accn, one.form,
             unit="USD/shares" if one.tag != "Assets" else "USD")
        for one in year_of("EarningsPerShareDiluted")
    ]  # fmt: skip
    book = filings(facts)
    figure = book.quarter("eps_diluted", book.years[0], 4)
    assert figure.value is None and "do not add up" in figure.note


def test_a_quarter_without_a_report_is_missing():
    facts = [one for one in year_of() if one.accn != "2025-2"]
    book = filings(facts)
    assert book.quarter("revenue", book.years[0], 4).value is None


def test_a_first_report_that_covers_nine_months_is_not_called_a_quarter():
    """A company listed during its year (Sandisk in 2025) starts with a later 10-Q."""
    facts = [one for one in year_of() if one.accn == "2025-3"]
    book = filings(facts)
    figure = book.quarter("revenue", book.years[0], 1)
    assert figure.value is None and "not one quarter" in figure.note
    assert book.year_to_date("revenue", book.years[0], book.reports[0]).value == 330 * M

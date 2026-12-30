"""The calendar rules, against the NYSE's own table (read on 30 December 2026)."""

from datetime import date, datetime, time

import pytest

from market_desk.sessions import (
    NEW_YORK,
    close_time,
    holidays,
    is_session,
    last_ready,
    next_open,
    sessions,
)

# https://www.nyse.com/trade/hours-calendars. The page prints "Tuesday, July 5" for 2028 and
# "Wednesday, July 5" for 2029; those weekdays are 4 July, which is used here.
NYSE = {
    2027: ["01-01", "01-18", "02-15", "03-26", "05-31", "06-18", "07-05", "09-06", "11-25",
           "12-24"],
    2028: ["01-17", "02-21", "04-14", "05-29", "06-19", "07-04", "09-04", "11-23", "12-25"],
    2029: ["01-01", "01-15", "02-19", "03-30", "05-28", "06-19", "07-04", "09-03", "11-22",
           "12-25"],
}  # fmt: skip
EARLY = {
    2027: ["11-26"],
    2028: ["07-03", "11-24"],
    2029: ["07-03", "11-23", "12-24"],
}


@pytest.mark.parametrize("year", NYSE)
def test_holidays_match_the_exchange(year):
    assert sorted(f"{day:%m-%d}" for day in holidays(year)) == NYSE[year]


@pytest.mark.parametrize("year", EARLY)
def test_early_closes_match_the_exchange(year):
    days = sessions(date(year, 1, 1), date(year, 12, 31))
    assert [f"{day:%m-%d}" for day in days if close_time(day) == time(13)] == EARLY[year]


def test_unplanned_closure_and_weekend():
    assert not is_session(date(2025, 1, 9))
    assert not is_session(date(2026, 12, 26))


def test_a_day_is_ready_only_after_the_close_and_the_wait():
    before = datetime(2026, 12, 29, 18, 29, tzinfo=NEW_YORK)
    after = datetime(2026, 12, 29, 18, 30, tzinfo=NEW_YORK)
    assert last_ready(before, 150) == date(2026, 12, 28)
    assert last_ready(after, 150) == date(2026, 12, 29)


def test_short_day_is_ready_earlier_and_a_holiday_never():
    assert last_ready(datetime(2026, 12, 24, 15, 30, tzinfo=NEW_YORK), 150) == date(2026, 12, 24)
    assert last_ready(datetime(2026, 12, 25, 23, 0, tzinfo=NEW_YORK), 150) == date(2026, 12, 24)


def test_next_open_skips_the_long_weekend():
    assert next_open(date(2026, 12, 24)) == datetime(2026, 12, 28, 9, 30, tzinfo=NEW_YORK)

"""US share trading days, worked out by rule.

The rules are tested against the NYSE's own table for 2027 to 2029. A closure nobody could plan
(a day of mourning, a storm) cannot be worked out, so it has to be added to SPECIAL_CLOSURES.
"""

from datetime import date, datetime, time, timedelta
from functools import cache
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
OPEN, CLOSE, EARLY_CLOSE = time(9, 30), time(16, 0), time(13, 0)
SPECIAL_CLOSURES = {date(2025, 1, 9): "Day of mourning for President Carter"}
MONDAY, THURSDAY, SATURDAY, SUNDAY = 0, 3, 5, 6
ONE_DAY = timedelta(days=1)


def _nth(year: int, month: int, weekday: int, count: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (count - 1))


def _easter(year: int) -> date:
    """Easter Sunday, by the anonymous Gregorian method."""
    a, (b, c) = year % 19, divmod(year, 100)
    (d, e), f = divmod(b, 4), (b + 8) // 25
    h = (19 * a + b - d - (b - f + 1) // 3 + 15) % 30
    i, k = divmod(c, 4)
    n = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * n) // 451
    month, day = divmod(h + n - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _observed(day: date) -> date:
    """A Saturday holiday moves to Friday and a Sunday holiday to Monday."""
    return day + {SATURDAY: -ONE_DAY, SUNDAY: ONE_DAY}.get(day.weekday(), timedelta(0))


@cache
def holidays(year: int) -> dict[date, str]:
    """Return the full-day closures of one year."""
    memorial = max(_nth(year, 5, MONDAY, n) for n in (4, 5) if _nth(year, 5, MONDAY, n).month == 5)
    days = {
        _nth(year, 1, MONDAY, 3): "Martin Luther King, Jr. Day",
        _nth(year, 2, MONDAY, 3): "Washington's Birthday",
        _easter(year) - 2 * ONE_DAY: "Good Friday",
        memorial: "Memorial Day",
        _observed(date(year, 6, 19)): "Juneteenth",
        _observed(date(year, 7, 4)): "Independence Day",
        _nth(year, 9, MONDAY, 1): "Labor Day",
        _nth(year, 11, THURSDAY, 4): "Thanksgiving Day",
        _observed(date(year, 12, 25)): "Christmas Day",
    }
    new_year = date(year, 1, 1)
    if new_year.weekday() != SATURDAY:  # the NYSE does not move it back into the old year
        days[_observed(new_year)] = "New Year's Day"
    days.update({day: why for day, why in SPECIAL_CLOSURES.items() if day.year == year})
    return days


def is_session(day: date) -> bool:
    """True when US share markets open on this day."""
    return day.weekday() < SATURDAY and day not in holidays(day.year)


def close_time(day: date) -> time:
    """4 pm, or 1 pm on the three kinds of short day."""
    day_after_thanksgiving = day == _nth(day.year, 11, THURSDAY, 4) + ONE_DAY
    eve = (day.month, day.day) in ((7, 3), (12, 24))
    return EARLY_CLOSE if is_session(day) and (eve or day_after_thanksgiving) else CLOSE


def sessions(first: date, last: date) -> list[date]:
    """Every trading day from first to last, both included."""
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return [day for day in days if is_session(day)]


def next_open(day: date) -> datetime:
    """When the market next opens after this day. Work done before then is on schedule."""
    day += ONE_DAY
    while not is_session(day):
        day += ONE_DAY
    return datetime.combine(day, OPEN, NEW_YORK)


def last_ready(now: datetime, ready_minutes: int) -> date:
    """The latest trading day whose closing prices should be final by now."""
    day = now.astimezone(NEW_YORK).date()
    while not is_session(day) or now < datetime.combine(day, close_time(day), NEW_YORK) + timedelta(
        minutes=ready_minutes
    ):
        day -= ONE_DAY
    return day

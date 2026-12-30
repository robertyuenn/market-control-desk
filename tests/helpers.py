"""Small invented companies and settings for the tests. No network, no real data."""

from datetime import date, datetime

from market_desk.figures import Fact, Filings
from market_desk.sessions import NEW_YORK
from market_desk.settings import Company, load_concepts, load_settings
from market_desk.store import Store

ONE = Company("ONE", 1, None, "One Inc.", "NYSE", "Test", "monitor", "1231")
TWO = Company("TWO", 2, 22, "Two Inc.", "Nasdaq", "Test", "monitor", "1231")
M = 1_000_000


def settings() -> dict:
    """The real limits, with a short price history so that tests are quick."""
    limits = load_settings()
    limits["prices"]["start"] = date(2026, 12, 1)
    return limits


def new_york(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=NEW_YORK)


def open_store(folder, source="sample") -> Store:
    return Store(folder / "desk.sqlite", source)


def fact(tag, start, end, value, accn, form="10-Q", filed=None, unit="USD") -> Fact:
    day = date.fromisoformat
    return Fact(
        tag, unit, day(start) if start else None, day(end), accn, value, form, day(filed or end)
    )


def year_of(tag="Revenues", first=2025, amounts=(100, 110, 120, 140), printed=True) -> list[Fact]:
    """One calendar year of reports: three 10-Qs and a 10-K, amounts in millions."""
    ends = [f"{first}-03-31", f"{first}-06-30", f"{first}-09-30", f"{first}-12-31"]
    starts = [f"{first}-01-01", f"{first}-04-01", f"{first}-07-01"]
    facts, total = [], 0
    for number, end in enumerate(ends):
        form, accn = ("10-K" if number == 3 else "10-Q"), f"{first}-{number + 1}"
        total += amounts[number]
        facts.append(fact("Assets", None, end, 1000 * M, accn, form))
        facts.append(fact(tag, starts[0], end, total * M, accn, form))
        if printed and number in (1, 2):
            facts.append(fact(tag, starts[number], end, amounts[number] * M, accn, form))
    return facts


def filings(facts: list[Fact]) -> Filings:
    return Filings(facts, load_concepts())

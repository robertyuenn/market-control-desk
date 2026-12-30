"""AFFO of the five research companies, copied line by line from their own releases.

AFFO is not in the SEC's structured data. So each figure in config/affo_2026q3.csv was read by hand
on a page, and has a link to it. This file adds the lines up again and compares them with the totals
the companies printed. A sum that does not fit is shown, never repaired.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from market_desk.errors import DeskError
from market_desk.settings import CONFIG

QUARTER = "2026q3"
QUARTER_END = "2026-09-30"
TOTALS = ("ffo", "core", "affo")
THOUSANDS = {"USD thousand": 1.0, "USD million": 1000.0, "thousand shares": 1.0,
             "million shares": 1000.0, "USD": 1.0}  # fmt: skip
LINK_STARTS = (
    "https://investor.", "https://s21.q4cdn.com/242389464/", "https://www.nasdaq.com/press-release/",
)  # fmt: skip


@dataclass(frozen=True)
class Item:
    """One printed line. value: USD thousand, thousand shares, or USD for one share."""

    ticker: str
    part: str
    line: str
    printed: float
    unit: str
    group: str
    link: str
    read_on: str
    second_reader: str

    @property
    def value(self) -> float:
        return self.printed * THOUSANDS[self.unit]


@dataclass(frozen=True)
class Check:
    """One total: as printed, and added up again. In USD thousand."""

    ticker: str
    total: str
    printed: float
    added: float
    allowed: float

    @property
    def fits(self) -> bool:
        return abs(self.printed - self.added) <= self.allowed


def load_items(name: str, folder: Path = CONFIG) -> list[Item]:
    """Read one file. Every row must have a known unit and a link."""
    items = []
    with (folder / f"{name}_{QUARTER}.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["unit"] not in THOUSANDS or not row["link"].startswith(LINK_STARTS):
                raise DeskError(f"{row['ticker']} {row['line']}: unknown unit or link.")
            row["printed"] = float(row.pop("amount"))
            items.append(Item(**row))
    return items


def check_totals(items: list[Item]) -> list[Check]:
    """Add the lines up from net income to each total. A rounded line may miss by half a unit."""
    checks = []
    for ticker in dict.fromkeys(item.ticker for item in items):
        running, lines = 0.0, 0
        for item in (one for one in items if one.ticker == ticker):
            if item.part == "start" or item.part.startswith("to_"):
                running, lines = running + item.value, lines + 1
            elif item.part in TOTALS:
                digits = 1 if ticker == "AMT" else 0  # AMT prints one decimal
                allowed = lines * 0.5 * THOUSANDS[item.unit] / 10**digits
                checks.append(Check(ticker, item.part, item.value, running, allowed))
                running, lines = item.value, 1
    return checks


def one(items: list[Item], ticker: str, part: str) -> Item:
    return next(item for item in items if (item.ticker, item.part) == (ticker, part))

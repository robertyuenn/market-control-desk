"""Reads the files in config/: limits, tag rules and the company list."""

import csv
import tomllib
from dataclasses import dataclass
from pathlib import Path

from market_desk.errors import DeskError

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config"


@dataclass(frozen=True)
class Company:
    """One company we follow. co_cik is a partner that files the same report jointly."""

    ticker: str
    cik: int
    co_cik: int | None
    name: str
    exchange: str
    group: str
    layer: str
    fiscal_year_end: str
    price_from: str = ""  # first trading day, for a company listed after the desk's first day


def load_settings(path: Path = CONFIG / "settings.toml") -> dict:
    """Return every limit, by section."""
    return tomllib.loads(path.read_text(encoding="utf-8"))


def load_concepts(path: Path = CONFIG / "concepts.toml") -> dict[str, dict]:
    """Return the tag rules, by figure."""
    return tomllib.loads(path.read_text(encoding="utf-8"))


def concepts_for(ticker: str, concepts: dict[str, dict]) -> dict[str, dict]:
    """The tag rules for one company, without tags known to hold something else there."""
    return {
        name: {**rule, "tags": []} if ticker in rule.get("not_for", []) else rule
        for name, rule in concepts.items()
    }


def load_companies(path: Path = CONFIG / "companies.csv") -> list[Company]:
    """Return the company list, and stop if a ticker or CIK appears twice."""
    with path.open(encoding="utf-8", newline="") as file:
        companies = [
            Company(**{**row, "cik": int(row["cik"]), "co_cik": int(row["co_cik"] or 0) or None})
            for row in csv.DictReader(file)
        ]
    for field in ("ticker", "cik"):
        values = [getattr(company, field) for company in companies]
        if len(values) != len(set(values)):
            raise DeskError(f"The company list has the same {field} twice.")
    return companies

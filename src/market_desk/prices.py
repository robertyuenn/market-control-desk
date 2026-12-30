"""Where closing prices come from. The daily run only knows the PriceSource interface.

SampleSource invents prices, so that everything can be tested without a key. They are not market
data and must never be shown as such. AlpacaSource reads real closes with the owner's own key.
"""

import json
import random
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

from market_desk.errors import DeskError, SourceBlocked
from market_desk.sessions import NEW_YORK, sessions
from market_desk.web import http_get


@dataclass(frozen=True)
class Bar:
    """One closing price as traded that day, not adjusted for later splits or dividends."""

    symbol: str
    day: date
    close: float
    volume: float


@dataclass(frozen=True)
class Action:
    """A split (amount = new shares for one old) or a cash dividend (USD per share)."""

    symbol: str
    day: date  # the ex-date
    kind: str  # "split" or "dividend"
    amount: float


class PriceSource(Protocol):
    """What any price provider must offer."""

    name: str

    def bars(self, symbols: list[str], first: date, last: date) -> list[Bar]: ...

    def actions(self, symbols: list[str], first: date, last: date) -> list[Action]: ...


@dataclass
class SampleSource:
    """Invented prices that are the same every time. Tests can plant faults in it."""

    name: str = "sample"
    since: date = date(2024, 12, 31)
    missing: set[tuple[str, date]] = field(default_factory=set)
    changed: dict[tuple[str, date], float] = field(default_factory=dict)
    splits: dict[tuple[str, date], float] = field(default_factory=dict)
    down: bool = False
    _paths: dict[str, dict[date, Bar]] = field(default_factory=dict)

    def _path(self, symbol: str, last: date) -> dict[date, Bar]:
        """A random walk seeded by the symbol. Always built from the same first day."""
        path = self._paths.get(symbol, {})
        if not path or max(path) < last:
            dice = random.Random(f"sample {symbol}")
            price, path = dice.uniform(40, 400), {}
            for day in sessions(self.since, last):
                price *= 1 + dice.gauss(0.0003, 0.012)
                price /= self.splits.get((symbol, day), 1.0)
                path[day] = Bar(symbol, day, round(price, 2), float(dice.randint(10**6, 10**7)))
            self._paths[symbol] = path
        return path

    def bars(self, symbols: list[str], first: date, last: date) -> list[Bar]:
        if self.down:
            raise DeskError("the sample source is switched off for this test.")
        found = []
        for symbol in symbols:
            for day, bar in self._path(symbol, last).items():
                if day < first or day > last or (symbol, day) in self.missing:
                    continue
                close = self.changed.get((symbol, day), bar.close)
                found.append(Bar(symbol, day, close, bar.volume))
        return found

    def actions(self, symbols: list[str], first: date, last: date) -> list[Action]:
        found = [
            Action(symbol, day, "split", ratio)
            for (symbol, day), ratio in self.splits.items()
            if symbol in symbols and first <= day <= last
        ]
        for number, symbol in enumerate(sorted(symbols)):
            if number % 3 == 0:  # every third company pays an invented dividend each quarter
                for day in sessions(first, last):
                    from_tenth = sessions(day.replace(day=10), day) if day.day >= 10 else []
                    if day.month % 3 == 0 and from_tenth == [day]:
                        found.append(Action(symbol, day, "dividend", 0.25))
        return found


class AlpacaSource:
    """Closing prices, splits and dividends from Alpaca's market data API.

    Written from Alpaca's documentation (read on 30 December 2026) and tested on made-up replies in
    the documented format. It has NOT been tried with a real key.
    """

    name = "alpaca"
    BARS = "https://data.alpaca.markets/v2/stocks/bars"
    ACTIONS = "https://data.alpaca.markets/v1/corporate-actions"
    PAGES = 200

    def __init__(self, key: str, secret: str, get: Callable[[str, dict], bytes] = http_get):
        self._headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
        self._get = get

    def _pages(self, address: str, query: dict) -> Iterable[dict]:
        """Follow next_page_token until the answer is complete."""
        token = None
        for _ in range(self.PAGES):
            page = {**query, **({"page_token": token} if token else {})}
            try:
                reply = json.loads(self._get(f"{address}?{urlencode(page)}", self._headers))
            except SourceBlocked as error:
                raise SourceBlocked(
                    f"{error} Check the key in .env, and whether the plan allows consolidated"
                    " (SIP) closes. The desk does not fall back to IEX-only prices."
                ) from None
            except ValueError:
                raise DeskError("Alpaca did not return valid JSON.") from None
            yield reply
            token = reply.get("next_page_token")
            if not token:
                return
        raise DeskError("Alpaca returned too many pages; the answer may be incomplete.")

    def bars(self, symbols: list[str], first: date, last: date) -> list[Bar]:
        """Daily closes over all US exchanges, as traded. feed=sip is asked for by name."""
        query = {
            "symbols": ",".join(symbols),
            "timeframe": "1Day",
            "start": datetime.combine(first, datetime.min.time(), NEW_YORK).isoformat(),
            "end": datetime.combine(last, datetime.max.time(), NEW_YORK)
            .replace(microsecond=0)
            .isoformat(),
            "adjustment": "raw",
            "feed": "sip",
            "limit": 10000,
        }
        found = []
        for page in self._pages(self.BARS, query):
            for symbol, rows in (page.get("bars") or {}).items():
                for row in rows:
                    when = datetime.fromisoformat(row["t"]).astimezone(NEW_YORK).date()
                    found.append(Bar(symbol, when, row["c"], row["v"]))
        return found

    def actions(self, symbols: list[str], first: date, last: date) -> list[Action]:
        """Splits and cash dividends by ex-date.

        Alpaca sorts by process date, which for a dividend is the pay date, so the search runs
        well past the last day and is then cut back to the ex-dates asked for.
        """
        query = {
            "symbols": ",".join(symbols),
            "types": "forward_split,reverse_split,cash_dividend",
            "start": first.isoformat(),
            "end": (last + timedelta(days=120)).isoformat(),
            "limit": 1000,
        }
        amounts: dict[tuple[str, date, str], float] = {}
        for page in self._pages(self.ACTIONS, query):
            groups = page.get("corporate_actions") or {}
            for name in ("forward_splits", "reverse_splits"):
                for row in groups.get(name, []):
                    key = (row["symbol"], date.fromisoformat(row["ex_date"]), "split")
                    amounts[key] = row["new_rate"] / row["old_rate"]
            for row in groups.get("cash_dividends", []):
                if row.get("ex_date"):  # two dividends on one ex-date are added together
                    key = (row["symbol"], date.fromisoformat(row["ex_date"]), "dividend")
                    amounts[key] = amounts.get(key, 0.0) + row["rate"]
        return [
            Action(symbol, day, kind, amount)
            for (symbol, day, kind), amount in sorted(amounts.items())
            if first <= day <= last
        ]


def read_env(path: Path) -> dict[str, str]:
    """Read NAME=value lines from .env. Values are never printed or logged."""
    if not path.exists():
        return {}
    pairs = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, mark, value = line.partition("=")
        if mark and not name.strip().startswith("#"):
            pairs[name.strip()] = value.strip().strip("'\"")
    return pairs


def open_source(name: str, env_file: Path) -> PriceSource:
    """Return the chosen source, or stop with a clear message if its key is not there."""
    if name == "sample":
        return SampleSource()
    if name != "alpaca":
        raise DeskError(f"There is no price source called {name!r}.")
    env = read_env(env_file)
    key, secret = env.get("ALPACA_KEY_ID", ""), env.get("ALPACA_SECRET_KEY", "")
    if not key or not secret:
        raise DeskError("ALPACA_KEY_ID or ALPACA_SECRET_KEY is empty in .env. See .env.example.")
    return AlpacaSource(key, secret)

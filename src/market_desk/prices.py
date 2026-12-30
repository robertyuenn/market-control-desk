"""Where closing prices come from. The daily run only knows the PriceSource interface.

SampleSource invents prices, so that everything can be tested without a key. They are not market
data and must never be shown as such. MassiveSource reads real closes with the owner's key.
"""

import csv
import json
import random
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

from market_desk.errors import DeskError, NotReady, SourceBlocked, require_number
from market_desk.sessions import NEW_YORK, sessions
from market_desk.settings import CONFIG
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
    """A split (new shares for one old), a cash dividend, or a spin-off (USD per old share)."""

    symbol: str
    day: date  # the ex-date
    kind: str  # "split", "dividend" or "spinoff"
    amount: float


@dataclass(frozen=True)
class Event:
    """A split or spin-off that a person checked, because the source shows it wrongly."""

    symbol: str
    day: date
    split: float  # new shares for one old; 1 for none
    child: str  # the new company, if there is one
    child_per_share: float  # its shares for one old share, before any split that day


def load_events(path: Path = CONFIG / "events.csv") -> list[Event]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            Event(
                row["ticker"], date.fromisoformat(row["day"]), float(row["split"]), row["child"],
                float(row["child_per_share"] or 0),
            )
            for row in csv.DictReader(file)
        ]  # fmt: skip


class PriceSource(Protocol):
    """What any price provider must offer."""

    name: str
    batch_days: int
    known: list[Event]  # splits and spin-offs a person checked

    def earliest(self) -> date:
        """The oldest day this source can give."""
        ...

    def bars(self, symbols: list[str], days: list[date]) -> list[Bar]: ...

    def actions(self, symbols: list[str], first: date, last: date) -> list[Action]: ...


@dataclass
class SampleSource:
    """Invented prices that are the same every time. Tests can plant faults in it."""

    name: str = "sample"
    batch_days: int = 1000
    since: date = date(2024, 12, 31)
    seed: str = ""  # another seed gives another invented market
    missing: set[tuple[str, date]] = field(default_factory=set)
    changed: dict[tuple[str, date], float] = field(default_factory=dict)
    splits: dict[tuple[str, date], float] = field(default_factory=dict)
    known: list[Event] = field(default_factory=list)
    down: bool = False
    late: date | None = None  # a day that is not out yet
    _paths: dict[str, dict[date, Bar]] = field(default_factory=dict)

    def _path(self, symbol: str, last: date) -> dict[date, Bar]:
        """A random walk seeded by the symbol. Always built from the same first day."""
        path = self._paths.get(symbol, {})
        if not path or max(path) < last:
            dice = random.Random(f"sample {self.seed}{symbol}")
            price, path = dice.uniform(40, 400), {}
            for day in sessions(self.since, last):
                price *= 1 + dice.gauss(0.0003, 0.012)
                price /= self.splits.get((symbol, day), 1.0)
                path[day] = Bar(symbol, day, round(price, 2), float(dice.randint(10**6, 10**7)))
            self._paths[symbol] = path
        return path

    def earliest(self) -> date:
        return self.since

    def bars(self, symbols: list[str], days: list[date]) -> list[Bar]:
        if self.down:
            raise DeskError("the sample source is switched off for this test.")
        if self.late in days:
            raise NotReady(f"the sample source has no prices for {self.late} yet.")
        found = []
        for symbol in symbols:
            path = self._path(symbol, max(days))
            for day in days:
                if day not in path or (symbol, day) in self.missing:
                    continue
                bar = path[day]
                close = self.changed.get((symbol, day), bar.close)
                found.append(Bar(symbol, day, close, bar.volume))
        return found

    def actions(self, symbols: list[str], first: date, last: date) -> list[Action]:
        found = [
            Action(symbol, day, "split", ratio)
            for (symbol, day), ratio in self.splits.items()
            if symbol in symbols and first <= day <= last
        ]
        for symbol in sorted(symbols):
            dice = random.Random(f"dividend {symbol}")
            pays, month, target = dice.random() < 2 / 3, dice.randrange(3), dice.randint(1, 25)
            amount = round(dice.uniform(0.1, 1.5), 2)
            if not pays:  # two in three pay each quarter, each company on its own date
                continue
            for day in sessions(first, last):
                due = day.month % 3 == month and day.day >= target
                if due and sessions(day.replace(day=target), day) == [day]:
                    found.append(Action(symbol, day, "dividend", amount))
        return found


class MassiveSource:
    """Closing prices, splits and dividends from Massive, on the free plan Stocks Basic.

    Written from Massive's documentation (read on 30 December 2026). The first real load, on
    29 December 2026 New York time, covered 497 days. The tests use made-up replies.

    One call gives every US share for one day, so a day costs one call. The free plan allows five
    calls a minute and reaches two years back, counted from the moment of the call.
    """

    name = "massive"
    batch_days = 5  # the daily run saves its work after this many days
    HOME = "https://api.massive.com"
    GAP = 12.5  # seconds between calls: just under five a minute
    PAGES = 50
    # "Attempted to request today's data before end of day" was seen on 29 December 2026.
    # "Your plan doesn't include this data timeframe" is in the documentation.
    ABOUT_TIME = ("before end of day", "data timeframe")

    def __init__(
        self,
        key: str,
        get: Callable[[str, dict], bytes] = http_get,
        wait: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], date] = lambda: datetime.now(NEW_YORK).date(),
        known: Iterable[Event] = (),
    ):
        self.known = list(known)
        self._headers = {"Authorization": f"Bearer {key}"}
        self._get, self._wait, self._clock, self._today = get, wait, clock, today
        self._last_call: float | None = None

    def earliest(self) -> date:
        """The oldest day to ask for. The plan's limit moves every day, so leave a week spare."""
        return self._today() - timedelta(days=2 * 365 - 7)

    def _call(self, address: str) -> dict:
        """One paced call. If the limit is hit all the same, wait a minute and try once more."""
        for attempt in (1, 2):
            if self._last_call is not None:
                self._wait(max(0.0, self._last_call + self.GAP - self._clock()))
            self._last_call = self._clock()
            try:
                reply = json.loads(self._get(address, self._headers))
            except SourceBlocked as error:
                if error.code == 429 and attempt == 1:
                    self._wait(61)
                    continue
                if error.code == 401:
                    raise SourceBlocked(f"{error} Check MASSIVE_API_KEY in .env.", 401) from None
                raise
            except ValueError:
                raise DeskError("Massive did not return valid JSON.") from None
            if not isinstance(reply, dict):
                raise DeskError("Massive's answer does not have the documented form.")
            return reply
        raise AssertionError("not reached")

    def bars(self, symbols: list[str], days: list[date]) -> list[Bar]:
        """Unadjusted daily closes, one call for each day."""
        wanted = set(symbols)
        return [bar for day in days for bar in self._one_day(day, wanted)]

    def _one_day(self, day: date, wanted: set[str]) -> list[Bar]:
        address = f"{self.HOME}/v2/aggs/grouped/locale/us/market/stocks/{day}?adjusted=false"
        try:
            reply = self._call(address)
        except SourceBlocked as error:
            # A 403 can mean three things; the message and the date tell them apart.
            about_time = any(words in error.said.lower() for words in self.ABOUT_TIME)
            if error.code != 403 or not about_time:
                raise
            if day >= self._today() - timedelta(days=4):
                raise NotReady(f"Massive has not released {day} to the free plan yet.") from None
            raise DeskError(f"Massive refuses {day}: older than the free plan reaches.") from None
        rows = reply.get("results") or []
        if not rows:
            raise NotReady(f"Massive has no prices for {day}: not ready, or an unplanned closure.")
        if reply.get("adjusted") is not False:
            raise DeskError(f"Massive sent split-adjusted prices for {day}; they are not used.")
        found = []
        for row in rows:
            if row.get("T") not in wanted:
                continue
            stamp = datetime.fromtimestamp(row["t"] / 1000, NEW_YORK).date()
            if stamp != day:
                raise DeskError(f"Massive answered {stamp} when asked for {day}.")
            found.append(Bar(row["T"], day, row.get("c"), row.get("v")))
        return found

    def _rows(self, path: str, query: dict) -> Iterable[dict]:
        """Follow next_url to the end. The key is only ever sent to Massive's own address."""
        address = f"{self.HOME}{path}?{urlencode({**query, 'limit': 5000})}"
        for _ in range(self.PAGES):
            reply = self._call(address)
            yield from reply.get("results") or []
            address = reply.get("next_url")
            if not address:
                return
            if not address.startswith(f"{self.HOME}/"):
                raise DeskError("Massive pointed to another address for the next page.")
        raise DeskError("Massive returned too many pages; the answer may be incomplete.")

    def actions(self, symbols: list[str], first: date, last: date) -> list[Action]:
        """Splits, cash dividends and spin-offs by ex-date, not adjusted for later splits.

        Massive has no spin-offs. It showed two as splits of 1.061 and 1.323 and left out a third,
        so the events in config/events.csv, checked by a person, take the place of its own.
        """
        names = ",".join(symbols)
        splits: dict[tuple[str, date], float] = {}
        between = {"execution_date.gte": str(first), "execution_date.lte": str(last)}
        for row in self._rows("/stocks/v1/splits", {"ticker.any_of": names, **between}):
            key = (row["ticker"], date.fromisoformat(row["execution_date"]))
            splits[key] = row["split_to"] / row["split_from"]
        dividends: dict[tuple[str, date], dict[str, float]] = {}
        between = {"ex_dividend_date.gte": str(first), "ex_dividend_date.lte": str(last)}
        for row in self._rows("/stocks/v1/dividends", {"ticker.any_of": names, **between}):
            if row.get("currency", "USD") != "USD":
                raise DeskError(f"{row['ticker']} has a dividend in {row['currency']}, not USD.")
            key = (row["ticker"], date.fromisoformat(row["ex_dividend_date"]))
            # two different dividends on one ex-date are added; the same record twice is not
            dividends.setdefault(key, {})[row["id"]] = row["cash_amount"]
        mine = [e for e in self.known if e.symbol in symbols and first <= e.day <= last]
        splits.update({(e.symbol, e.day): e.split for e in mine})
        spinoffs = [
            Action(e.symbol, e.day, "spinoff", e.child_per_share * self._child_close(e))
            for e in mine
            if e.child
        ]
        return (
            [Action(who, day, "split", ratio) for (who, day), ratio in sorted(splits.items())]
            + [
                Action(who, day, "dividend", sum(parts.values()))
                for (who, day), parts in sorted(dividends.items())
            ]
            + spinoffs
        )

    def _child_close(self, event: Event) -> float:
        """The new company's first close, which is what one of its shares is taken to be worth."""
        for bar in self._one_day(event.day, {event.child}):
            return require_number(bar.close, f"{event.child} close", positive=True)
        raise DeskError(f"Massive has no price for {event.child} on {event.day}.")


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
    if name == "sample":  # with one invented split, so that the demo shows how it is handled
        return SampleSource(splits={("NVDA", date(2026, 11, 16)): 3.0})
    if name != "massive":
        raise DeskError(f"There is no price source called {name!r}.")
    key = read_env(env_file).get("MASSIVE_API_KEY", "")
    if not key:
        raise DeskError("MASSIVE_API_KEY is empty in .env. See .env.example.")
    return MassiveSource(key, known=load_events())

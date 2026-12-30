"""One unattended run: catch up on trading days, refresh SEC data, and say how it went.

Running it again changes nothing if nothing changed outside. A day turns red when a price is
missing or wrong, or when the SEC part failed on that run. Red days are tried again next time.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from fractions import Fraction

from market_desk.errors import DeskError, NotReady, require_number
from market_desk.links import filing_link
from market_desk.prices import Bar, PriceSource
from market_desk.sec_client import SecClient
from market_desk.sec_load import SecNews, refresh
from market_desk.sessions import NEW_YORK, is_session, last_ready, next_open, sessions
from market_desk.settings import Company
from market_desk.store import Store

GREEN, AMBER, RED = "green", "amber", "red"


@dataclass
class DayResult:
    """How one trading day ended."""

    day: date
    colour: str
    timing: str  # "on schedule", or "caught up" when done after the market opened again
    reasons: list[str]


@dataclass
class RunResult:
    """Everything the status page needs to say."""

    run: str
    now: datetime
    source: str
    target: date
    days: list[DayResult] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    price_corrections: int = 0
    news: SecNews | None = None
    unfinished: list[str] = field(default_factory=list)
    not_ready: str = ""  # the newest day is not out yet, and there is still time

    @property
    def colour(self) -> str:
        if self.problems or any(day.colour == RED for day in self.days):
            return RED
        amber = self.not_ready or any(day.colour == AMBER for day in self.days)
        return AMBER if amber else GREEN


def is_simple(ratio: float) -> bool:
    """True for a real split such as 3 for 2, 1 for 10 or 21 for 20. Spin-offs give odd ratios."""
    return abs(float(Fraction(ratio).limit_denominator(20)) - ratio) < 1e-4


class DailyRun:
    """Holds the parts of one run. Call go()."""

    def __init__(
        self,
        store: Store,
        source: PriceSource,
        companies: list[Company],
        settings: dict,
        now: datetime,
        sec: SecClient | None = None,
        tags: set[str] | None = None,
        say: Callable[[str], None] = lambda text: None,
        watch: Iterable[str] = (),  # shares we hold: their 8-Ks are read for splits and spin-offs
    ):
        self.store, self.source, self.companies = store, source, companies
        self.settings, self.now, self.sec, self.tags = settings, now, sec, tags or set()
        self.say, self.watch = say, set(watch)
        self.symbols = [company.ticker for company in companies]
        self.run = f"{now.astimezone(NEW_YORK):%Y%m%d-%H%M%S}"
        self.bad: dict[date, list[str]] = {}
        self.alerts: dict[str, list[str]] = {}

    def go(self) -> RunResult:
        """Do the whole run. Data errors end up in the result, not as a crash."""
        prices = self.settings["prices"]
        target = last_ready(self.now, prices["ready_time"])
        result = RunResult(self.run, self.now, self.source.name, target)
        result.unfinished = self.store.unfinished_runs()
        self._log("start", f"source {self.source.name}, target {target}")

        if self.sec:
            self._sec(result)
        held = self.store.day_statuses()
        start = str(max(prices["start"], self.source.earliest()))
        self.start = date.fromisoformat(self.store.remember("first_day", start))
        every = sessions(self.start, target)
        pending = [day for day in every if held.get(str(day), (RED,))[0] == RED]
        window = every[-prices["recheck_sessions"] :]
        self._prices(result, pending, sorted({*pending, *window}))
        self._late_alerts(result, window)
        self.store.commit()
        self._log("end", result.colour)
        return result

    def _log(self, event: str, detail: str) -> None:
        self.store.log(self.run, self.now.isoformat(timespec="seconds"), event, detail)

    # --- SEC ---

    def _sec(self, result: RunResult) -> None:
        since = str(self.settings["facts"]["from"])
        try:
            news = refresh(self.store, self.sec, self.companies, self.tags, since, self.run)
        except DeskError as error:
            result.problems.append(f"SEC data: {error}")
        else:
            result.news = news
            result.problems += [f"SEC data: {error}" for error in news.errors]
        for problem in result.problems:
            self._log("problem", problem)

    # --- prices ---

    def _prices(self, result: RunResult, pending: list[date], wanted: list[date]) -> None:
        """Work through the days in small batches. What is done stays done if the run stops."""
        if not wanted:
            return
        size = self.source.batch_days
        batches = [wanted[at : at + size] for at in range(0, len(wanted), size)]
        try:
            self._save_actions(result, wanted[0], wanted[-1])
            self.alerts = self._event_alerts()
            for number, days in enumerate(batches, 1):
                mine = [day for day in pending if day in days]
                try:
                    bars = self.source.bars(self.symbols, days)
                except NotReady as error:
                    if days[-1] != result.target or self.now >= next_open(result.target):
                        raise
                    result.not_ready = str(error)
                    self._log("not ready", str(error))
                    mine = [day for day in mine if day != result.target]
                    days = [day for day in days if day != result.target]
                    bars = self.source.bars(self.symbols, days) if days else []
                self._save_bars(result, bars, set(days))
                self._judge_all(result, mine)
                self.store.commit()
                if len(batches) > 1:
                    self.say(f"prices to {wanted[min(number * size, len(wanted)) - 1]}")
        except DeskError as error:
            result.problems.append(f"Prices: {error}")
            self._log("problem", f"Prices: {error}")
            done = {day.day for day in result.days}
            for day in pending:
                if day not in done:
                    self._finish(result, day, [f"prices not received: {error}"], [])

    def _save_actions(self, result: RunResult, first: date, last: date) -> None:
        """Splits, dividends and spin-offs, from some weeks back, because some are reported late."""
        first = max(self.start, first - timedelta(days=self.settings["prices"]["action_days"]))
        first = min([first, *self._events_not_held(last)])
        for action in self.source.actions(self.symbols, first, last):
            amount = require_number(action.amount, f"{action.symbol} {action.kind}", positive=True)
            if action.kind == "split" and not is_simple(amount):
                problem = (
                    f"{action.symbol} {action.day}: the source lists a split of {amount:g}, which"
                    " is no usual ratio. It may be a spin-off. Check it and add it to events.csv"
                )
                result.problems.append(problem)
                self._log("problem", problem)
                continue
            self.store.save_action(action.symbol, str(action.day), action.kind, amount, self.run)

    def _events_not_held(self, last: date) -> list[date]:
        """Days of checked events that the store has wrongly or not at all, however long ago."""
        splits, spinoffs = self.store.actions("split"), self.store.actions("spinoff")
        oldest = max(self.start, self.source.earliest())
        return [
            event.day
            for event in self.source.known
            if event.symbol in self.symbols
            and oldest <= event.day <= last
            and (
                splits.get((event.symbol, str(event.day)), 1.0) != event.split
                or (event.child and (event.symbol, str(event.day)) not in spinoffs)
            )
        ]

    def _judge_all(self, result: RunResult, pending: list[date]) -> None:
        if not pending:
            return
        before = self.store.last_prices_before(str(pending[0]))
        for day in sessions(pending[0], pending[-1]):
            held = self.store.prices_on(str(day))
            if day in pending:
                self._judge(result, day, held, before)
            before.update({symbol: (str(day), *price) for symbol, price in held.items()})

    def _save_bars(self, result: RunResult, bars: list[Bar], wanted: set[date]) -> None:
        """Store usable prices. Write down the unusable ones; they are never stored."""
        seen: dict[tuple[str, date], float] = {}
        corrected: dict[date, list[str]] = {}
        for bar in bars:
            if bar.day not in wanted:
                if not is_session(bar.day):
                    problem = f"{bar.symbol} has a price for {bar.day}, when the market was closed"
                    result.problems.append(problem)
                continue
            try:
                close = require_number(bar.close, f"{bar.symbol} close", positive=True)
                volume = require_number(bar.volume, f"{bar.symbol} volume")
            except DeskError as error:
                self.bad.setdefault(bar.day, []).append(str(error))
                continue
            if seen.setdefault((bar.symbol, bar.day), close) != close:
                self.bad.setdefault(bar.day, []).append(f"{bar.symbol} has two different closes")
                continue
            old = self.store.save_price(bar.symbol, str(bar.day), close, volume, self.run)
            if old is not None:
                note = f"{bar.symbol} close corrected from {old:,.2f} to {close:,.2f}"
                corrected.setdefault(bar.day, []).append(note)
        result.price_corrections = sum(len(notes) for notes in corrected.values())
        for day, notes in sorted(corrected.items()):
            self._mark_corrected(result, day, notes)

    def _mark_corrected(self, result: RunResult, day: date, notes: list[str]) -> None:
        """A finished day whose close changed turns amber. How it was first timed stays."""
        held = self.store.day_statuses().get(str(day))
        if held is None or held[0] == RED:
            return  # the day is about to be judged anyway
        reasons = [*held[2], *notes]
        self.store.add_day_status(str(day), AMBER, held[1], reasons, self.run)
        result.days.append(DayResult(day, AMBER, held[1], reasons))

    def _judge(self, result: RunResult, day: date, held: dict, before: dict) -> None:
        """Decide the colour of one day from the prices held for it and the ones before."""
        errors = list(self.bad.get(day, []))
        expected = [one.ticker for one in self.companies if one.price_from <= str(day)]
        missing = [symbol for symbol in expected if symbol not in held]
        if len(missing) == len(expected):
            errors.append("no prices at all: an unplanned market closure, or the source failed")
        elif missing:
            errors.append(f"no price for {', '.join(missing)}")
        self._finish(result, day, errors, self._warnings(day, held, before))

    def _warnings(self, day: date, held: dict, before: dict) -> list[str]:
        """What is possible but needs a second look."""
        warnings = list(self.alerts.get(str(day), []))
        splits, spinoffs = self.store.actions("split"), self.store.actions("spinoff")
        limit = self.settings["prices"]["jump_share"]
        for symbol, (close, volume) in sorted(held.items()):
            if symbol not in before:
                continue
            then, old_close, old_volume = before[symbol]
            ratio = 1.0
            for (who, when), amount in splits.items():
                if who == symbol and then < when <= str(day):
                    ratio *= amount
            given = sum(
                amount
                for (who, when), amount in spinoffs.items()
                if who == symbol and then < when <= str(day)
            )
            move = (close * ratio + given) / old_close - 1
            if abs(move) > limit:
                warnings.append(
                    f"{symbol} moved {move:+.0%} from {then}, after any split or spin-off"
                )
            if close == old_close and volume in (0, old_volume):
                warnings.append(f"{symbol} has the same close and volume as {then}: stale?")
        return warnings

    def _event_alerts(self) -> dict[str, list[str]]:
        """Filings that may mean a split or spin-off, by the first session on or after their day.

        The price source can leave such an event out, and the price need not show it.
        """
        rules = self.settings["events"]
        held = [key for kind in ("split", "spinoff") for key in self.store.actions(kind)]
        alerts: dict[str, list[str]] = {}
        for company in self.companies:
            if company.ticker not in self.watch:
                continue
            for accn, filed, items in self.store.items(company.cik):
                codes = [code for code in items.split(",") if code in rules["codes"]]
                day = date.fromisoformat(filed)
                known = any(
                    who == company.ticker
                    and abs((date.fromisoformat(when) - day).days) <= rules["near_days"]
                    for who, when in held
                )
                if not codes or known:
                    continue
                session = str(sessions(day, day + timedelta(days=10))[0])
                alerts.setdefault(session, []).append(
                    f"{company.ticker} filed an 8-K on {filed} with item {' and '.join(codes)}:"
                    " check for a split or spin-off, and add it to events.csv if there is one."
                    f" {filing_link(company.cik, accn)}"
                )
        return alerts

    def _late_alerts(self, result: RunResult, window: list[date]) -> None:
        """Filings that were not held yet when a recent day was judged."""
        statuses, alerts = self.store.day_statuses(), self._event_alerts()
        for day in map(str, window):
            said = statuses[day][2] if day in statuses else []
            notes = [text for text in alerts.get(day, []) if text not in said]
            if notes:
                self._mark_corrected(result, date.fromisoformat(day), notes)

    def _finish(self, result: RunResult, day: date, errors: list[str], warnings: list[str]):
        colour = RED if errors else AMBER if warnings else GREEN
        if day == result.target and result.problems and not errors:
            colour, errors = RED, [*result.problems]
        timing = "on schedule" if self.now < next_open(day) else "caught up"
        reasons = [*errors, *warnings]
        result.days.append(DayResult(day, colour, timing, reasons))
        held = self.store.day_statuses().get(str(day))
        if held is None or held[0] != colour or held[2] != reasons:
            self.store.add_day_status(str(day), colour, timing, reasons, self.run)

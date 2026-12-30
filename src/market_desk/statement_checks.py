"""Checks on the financial statements that companies filed.

Each check gives one of three answers:
  pass          the numbers agree within rounding;
  flag          a person should look; it is a question, not proof of an error;
  not testable  the company does not tag what the check needs, and the reason is given.
A figure that this tool worked out is never used to "prove" the sum it came from.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from market_desk.figures import Fact, Figure, Filings, Report, Year, near, unit_of

CASH = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
CASH_WIDE = CASH + "IncludingDisposalGroupAndDiscontinuedOperations"
CHANGE = CASH + "PeriodIncreaseDecreaseIncludingExchangeRateEffect"
CHANGE_BEFORE_FX = CASH + "PeriodIncreaseDecreaseExcludingExchangeRateEffect"
FX = (
    "EffectOfExchangeRateOn" + CASH,
    "EffectOfExchangeRateOn" + CASH + "IncludingDisposalGroupAndDiscontinuedOperations",
    "EffectOfExchangeRateOn" + CASH + "DisposalGroupIncludingDiscontinuedOperations",
)
RESTRICTED = (
    ("RestrictedCashAndCashEquivalents",),
    ("RestrictedCash",),
    ("RestrictedCashCurrent", "RestrictedCashNoncurrent"),
    ("RestrictedCashAndCashEquivalentsAtCarryingValue", "RestrictedCashNoncurrent"),
    ("RestrictedCashAndCashEquivalentsAtCarryingValue",
     "RestrictedCashAndCashEquivalentsNoncurrent"),
    ("RestrictedCashCurrent", "RestrictedCashAndCashEquivalentsNoncurrent"),
)  # fmt: skip
CHECKS = {
    "balance": "Assets = liabilities + equity + temporary equity",
    "balance_total": "Assets = the printed total of liabilities and equity",
    "cash_roll": "Opening cash + change = closing cash",
    "cash_parts": "Operating + investing + financing + currency effect = change in cash",
    "cash_to_balance_sheet": "Cash flow closing cash = balance sheet cash + restricted cash",
    "quarters_add": "Printed quarter + earlier year to date = printed year to date",
    "jump": "Unusual change from a year earlier",
    "to_explain": "Something to explain, not an error: one quarter's operating cash flow",
    "tag_change": "The tag behind a figure changed from the report before",
    "restated": "A later report shows a different amount for the same period",
    "stale": "A report is later than its deadline",
    "waiting": "A report is filed but its numbers are not in the SEC data yet",
}
WATCHED_FIGURES = ("revenue", "net_income_total", "cash_from_operations", "capex", "assets")


@dataclass(frozen=True)
class Result:
    """One answer of one check for one report."""

    ticker: str
    check: str
    end: date
    status: str  # "pass", "flag" or "not testable"
    detail: str
    difference: float | None = None
    accn: str = ""


class StatementChecks:
    """Runs every check on one company."""

    def __init__(
        self, ticker: str, filings: Filings, limits: dict, since: date, deep: bool = False
    ):
        self.ticker, self.filings, self.limits, self.since = ticker, filings, limits, since
        self.deep = deep  # one of the companies we research, so watch its quarters too

    def run(self, today: date, waiting: str | None = None) -> list[Result]:
        """Every answer for reports from `since` on. waiting names a report without numbers."""
        results: list[Result] = []
        for year in self.filings.years:
            for report in year.reports:
                if report.end < self.since:
                    continue
                results += [
                    *self._balance(report),
                    *self._cash(year, report),
                    *self._quarters_add(year, report),
                    *self._against_last_year(year, report),
                    *self._restated(year, report),
                ]
        results += self._freshness(today, waiting)
        return results

    # --- helpers ---

    def _get(self, report: Report, tag: str, start: date | None = None) -> Fact | None:
        return self.filings._in_report(report, tag, "USD", start)

    def _compare(
        self, check: str, report: Report, left: float, parts: list[float], detail: str
    ) -> Result:
        """Pass when left equals the sum of the parts, within the rounding of the report."""
        difference = left - sum(parts)
        allowed = max(
            self.limits["rounding_units"] * unit_of([left, *parts]),
            self.limits["rounding_share"] * abs(left),
        )
        status = "pass" if abs(difference) <= allowed else "flag"
        return Result(self.ticker, check, report.end, status, detail, difference, report.accn)

    def _not_testable(self, check: str, report: Report, why: str) -> Result:
        return Result(self.ticker, check, report.end, "not testable", why, None, report.accn)

    # --- the balance sheet ---

    def _balance(self, report: Report) -> Iterator[Result]:
        assets = self._get(report, "Assets")
        total = self._get(report, "LiabilitiesAndStockholdersEquity")
        if assets and total:
            yield self._compare("balance_total", report, assets.value, [total.value], "")
        else:
            yield self._not_testable("balance_total", report, "a printed total is missing")

        liabilities = self.filings.balance("liabilities", report)
        equity = self.filings.balance("equity_total", report)
        if not assets or liabilities.how != "reported" or equity.value is None:
            why = "no printed total for liabilities; the figure shown is assets less equity"
            yield self._not_testable("balance", report, why)
            return
        between = [fact.value for fact in self.filings.temporary_equity(report)]
        detail = "with temporary equity" if between else ""
        yield self._compare(
            "balance", report, assets.value, [liabilities.value, equity.value, *between], detail
        )

    # --- cash ---

    def _cash(self, year: Year, report: Report) -> Iterator[Result]:
        tag = CASH if self._get(report, CASH) else CASH_WIDE
        closing = self._get(report, tag)
        change = self._get(report, CHANGE, year.first_day)
        before_fx = self._get(report, CHANGE_BEFORE_FX, year.first_day)
        fx = next((fact for tag in FX if (fact := self._get(report, tag, year.first_day))), None)
        yield self._cash_roll(year, report, tag, closing, change, before_fx, fx)
        yield self._cash_parts(year, report, change, before_fx, fx)
        yield self._cash_to_balance_sheet(report, closing)

    def _cash_roll(self, year, report, tag, closing, change, before_fx, fx) -> Result:
        opening = next(
            (
                fact
                for fact in self.filings.by_report.get((report.accn, tag), [])
                if near(fact.end, year.first_day - timedelta(days=1))
            ),
            None,
        )
        moves = [change.value] if change else []
        if not change and before_fx:
            moves = [before_fx.value] + ([fx.value] if fx else [])
        if not (opening and closing and moves):
            return self._not_testable("cash_roll", report, "opening, change or closing not tagged")
        return self._compare("cash_roll", report, closing.value, [opening.value, *moves], "")

    def _cash_parts(self, year, report, change, before_fx, fx) -> Result:
        flows = [
            self.filings.year_to_date(f"cash_from_{part}", year, report).value
            for part in ("operations", "investing", "financing")
        ]
        target = change or before_fx
        if target is None or None in flows:
            return self._not_testable("cash_parts", report, "a cash flow total is not tagged")
        parts = flows + ([fx.value] if change and fx else [])
        result = self._compare("cash_parts", report, target.value, parts, "")
        if result.status == "flag" and not fx:
            why = "does not add up, and no currency effect is tagged"
            return Result(
                self.ticker, "cash_parts", report.end, "flag", why, result.difference, report.accn
            )
        return result

    def _cash_to_balance_sheet(self, report: Report, closing: Fact | None) -> Result:
        check = "cash_to_balance_sheet"
        cash = self._get(report, "CashAndCashEquivalentsAtCarryingValue")
        if not cash or not closing:
            return self._not_testable(check, report, "one of the two cash balances is not tagged")
        plain = self._compare(check, report, closing.value, [cash.value], "no restricted cash")
        if plain.status == "pass":
            return plain
        for tags in RESTRICTED:
            found = [fact.value for tag in tags if (fact := self._get(report, tag))]
            if found:
                result = self._compare(
                    check, report, closing.value, [cash.value, *found], "with restricted cash"
                )
                if result.status == "pass":
                    return result
        if closing.value > cash.value:
            why = f"USD {closing.value - cash.value:,.0f} of other cash is not fully tagged"
            return self._not_testable(check, report, why)
        why = "the balance sheet shows more cash than the cash flow statement"
        gap = closing.value - cash.value
        return Result(self.ticker, check, report.end, "flag", why, gap, report.accn)

    # --- quarters, changes and restatements ---

    def _quarters_add(self, year: Year, report: Report) -> Iterator[Result]:
        """Only printed numbers count here. A quarter we worked out would agree by design."""
        place = year.reports.index(report)
        if place == 0:
            return
        before = year.reports[place - 1]
        for concept in ("revenue", "net_income_total"):
            now = self.filings.year_to_date(concept, year, report)
            then = self.filings.year_to_date(concept, year, before)
            quarter = self.filings._flow(concept, "quarter", report, before.end + timedelta(days=1))
            if None in (now.value, then.value, quarter.value) or now.tag != quarter.tag:
                if report is not year.annual:  # a 10-K rarely prints the fourth quarter
                    why = f"{concept}: the quarter or the year to date is not printed"
                    yield self._not_testable("quarters_add", report, why)
                continue
            yield self._compare(
                "quarters_add", report, now.value, [then.value, quarter.value], concept
            )

    def _same_period_last_year(self, year: Year, report: Report) -> tuple[Year, Report] | None:
        for other in self.filings.years:
            for candidate in other.reports:
                if near(candidate.end, report.end - timedelta(days=364)):
                    same_kind = (candidate is other.annual) == (report is year.annual)
                    return (other, candidate) if same_kind else None
        return None

    def _against_last_year(self, year: Year, report: Report) -> Iterator[Result]:
        yield from self._tag_change(year, report)
        match = self._same_period_last_year(year, report)
        for concept in ("revenue", "assets") if match else ():
            now, then = self._pick(concept, year, report), self._pick(concept, *match)
            if now.value is None or then.value is None or then.value <= 0:
                continue
            move = now.value / then.value - 1
            status = "flag" if abs(move) > self.limits["jump_share"] else "pass"
            detail = f"{concept} {move:+.0%} on a year earlier"
            yield Result(self.ticker, "jump", report.end, status, detail, None, report.accn)
        if self.deep and match:
            yield self._quarter_to_explain("cash_from_operations", year, report, *match)

    def _quarter_to_explain(
        self, concept: str, year: Year, report: Report, old_year: Year, old: Report
    ) -> Result:
        """Compare one quarter alone. Year to date can hide a bad quarter behind two good ones."""
        now = self.filings.quarter(concept, year, year.reports.index(report) + 1).value
        then = self.filings.quarter(concept, old_year, old_year.reports.index(old) + 1).value
        if now is None or then is None:
            status, detail = "not testable", f"{concept}: one of the two quarters is missing"
        else:
            far = then <= 0 or abs(now / then - 1) > self.limits["jump_share"]
            status = "flag" if far else "pass"
            change = f" ({now / then - 1:+.0%})" if then > 0 else ""
            detail = (
                f"{concept}, quarter alone: {now / 1e6:,.0f}m against"
                f" {then / 1e6:,.0f}m a year earlier{change}"
            )
        return Result(self.ticker, "to_explain", report.end, status, detail, None, report.accn)

    def _tag_change(self, year: Year, report: Report) -> Iterator[Result]:
        """Compare with the report just before, so that one change is flagged once."""
        pairs = [(owner, one) for owner in self.filings.years for one in owner.reports]
        place = pairs.index((year, report))
        if place == 0:
            return
        for concept in WATCHED_FIGURES:
            now, then = self._pick(concept, year, report), self._pick(concept, *pairs[place - 1])
            if now.value is None or then.value is None:
                continue
            changed = now.tag != then.tag
            detail = f"{concept}: {then.tag} became {now.tag}" if changed else concept
            status = "flag" if changed else "pass"
            yield Result(self.ticker, "tag_change", report.end, status, detail, None, report.accn)

    def _pick(self, concept: str, year: Year, report: Report) -> Figure:
        if concept == "assets":
            return self.filings.balance(concept, report)
        return self.filings.year_to_date(concept, year, report)

    def _restated(self, year: Year, report: Report) -> Iterator[Result]:
        for concept in WATCHED_FIGURES:
            figure = self._pick(concept, year, report)
            if figure.value is None or figure.how != "reported":
                continue
            if figure.restated is None:
                yield Result(self.ticker, "restated", report.end, "pass", concept)
                continue
            detail = f"{concept}: first {figure.value:,.0f}, later {figure.restated:,.0f}"
            yield Result(
                self.ticker, "restated", report.end, "flag", detail,
                figure.restated - figure.value, report.accn,
            )  # fmt: skip

    # --- is the data up to date? ---

    def _freshness(self, today: date, waiting: str | None) -> Iterator[Result]:
        if waiting:
            yield Result(self.ticker, "waiting", today, "flag", waiting)
        if not self.filings.reports:
            yield Result(self.ticker, "stale", today, "flag", "no report found")
            return
        last = self.filings.reports[-1]
        year = self.filings.years[-1]
        annual_next = year.annual is None and len(year.quarters) == 3
        days = self.limits["stale_days_annual" if annual_next else "stale_days_quarter"]
        due = last.end + timedelta(days=98 + days)  # a quarter lasts at most 14 weeks
        if annual_next:
            due += timedelta(days=21)  # Costco and PepsiCo have a fourth quarter of 16 or 17 weeks
        late = today > due and not waiting
        kind = "10-K" if annual_next else "10-Q"
        detail = f"last report covers to {last.end}; the next {kind} is due by {due}"
        yield Result(self.ticker, "stale", last.end, "flag" if late else "pass", detail)

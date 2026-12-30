"""Turns tagged facts into figures that can be traced, or says "missing".

Three ideas carry this file.
1. A report speaks for itself. Each 10-K or 10-Q is read on its own: its own balance sheet date,
   its own year-to-date column, its own quarter column. Figures from two reports are only mixed
   when a quarter has to be worked out, and then both sources are kept.
2. A quarter that is not printed is worked out: year to date less the previous year to date, and
   for the fourth quarter the year less nine months, always with the same tag on both sides and
   always as first reported. Later restatements are shown beside the figure, never mixed in.
3. When the rule cannot decide, the figure is missing and the reason is written down.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

REPORTS = ("10-K", "10-Q")
CONTEXT_DAYS = 7  # a report's period can differ by a few days from the tagged period
LONGEST_YEAR = 380  # days; a 53-week year has 371
LONGEST_QUARTER = 125  # days; Costco's fourth quarter can have 17 weeks, which is 119
PARTIAL_WINDOW = 730  # days; an old tagging slip must not decide how a tag is read today
LARGEST_UNIT = 1e6  # no company here rounds its statements more coarsely than to the million
MINORITY_INCOME = "NetIncomeLossAttributableToNoncontrollingInterest"
REDEEMABLE_INCOME = "NetIncomeLossAttributableToRedeemableNoncontrollingInterest"
TO_COMMON = "NetIncomeLossAvailableToCommonStockholdersBasic"
TEMPORARY_EQUITY = (
    "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
    "RedeemableNoncontrollingInterestEquityRedemptionValue",
)


@dataclass(frozen=True)
class Fact:
    """One tagged number, exactly as the SEC shows it."""

    tag: str
    unit: str
    start: date | None
    end: date
    accn: str
    value: float
    form: str
    filed: date


@dataclass(frozen=True)
class Report:
    """One 10-K or 10-Q: its accession number and the period it covers."""

    accn: str
    form: str
    filed: date
    end: date


@dataclass(frozen=True)
class Figure:
    """One figure for one period. value is None when it is missing; note says why."""

    concept: str
    period: str  # "balance", "year to date", "quarter" or "year"
    end: date
    value: float | None
    how: str  # "reported", "worked out" or "missing"
    sources: tuple[Fact, ...] = ()
    note: str = ""
    restated: float | None = None

    @property
    def tag(self) -> str:
        return " and ".join(dict.fromkeys(fact.tag for fact in self.sources))


@dataclass
class Year:
    """One fiscal year: up to three 10-Q reports, then the 10-K when it is out."""

    first_day: date
    quarters: list[Report] = field(default_factory=list)
    annual: Report | None = None

    @property
    def reports(self) -> list[Report]:
        return self.quarters + ([self.annual] if self.annual else [])


def make_facts(rows: list[tuple]) -> list[Fact]:
    """Turn store rows (tag, unit, start, end, accn, value, form, filed) into facts."""
    day = date.fromisoformat
    return [
        Fact(tag, unit, day(start) if start else None, day(end), accn, value, form, day(filed))
        for tag, unit, start, end, accn, value, form, filed in rows
    ]


def near(a: date, b: date) -> bool:
    return abs((a - b).days) <= CONTEXT_DAYS


def unit_of(values: list[float]) -> float:
    """The unit a set of numbers is rounded to: 1, 1,000, 100,000 or 1,000,000, for example."""
    unit = LARGEST_UNIT
    while unit > 1 and any(value % unit for value in values):
        unit /= 10
    return unit


def beyond_rounding(a: float, b: float) -> bool:
    """True if two amounts differ by more than one unit of the coarser rounding."""
    return abs(a - b) > max(unit_of([a]), unit_of([b]))


class Filings:
    """All facts of one company, arranged by report, with the rules for picking a figure."""

    def __init__(self, facts: list[Fact], concepts: dict[str, dict], partial_share: float = 0.005):
        self.concepts = concepts
        self.partial_share = partial_share
        self.by_report: dict[tuple[str, str], list[Fact]] = defaultdict(list)
        self.by_period: dict[tuple, list[Fact]] = defaultdict(list)
        for fact in sorted(facts, key=lambda fact: (fact.filed, fact.accn)):
            self.by_report[fact.accn, fact.tag].append(fact)
            self.by_period[fact.tag, fact.unit, fact.start, fact.end].append(fact)
        self.reports = self._find_reports(facts)
        self.years = self._find_years()
        self._apart: dict[tuple[str, str], list[date]] = {}

    @staticmethod
    def _find_reports(facts: list[Fact]) -> list[Report]:
        """One report per balance sheet date: the first one filed. Amendments are left out."""
        latest: dict[str, Fact] = {}
        for fact in facts:
            if fact.form in REPORTS and fact.tag in ("Assets", "LiabilitiesAndStockholdersEquity"):
                known = latest.get(fact.accn)
                if known is None or fact.end > known.end:
                    latest[fact.accn] = fact
        by_end: dict[date, Report] = {}
        for fact in sorted(latest.values(), key=lambda fact: (fact.filed, fact.accn)):
            by_end.setdefault(fact.end, Report(fact.accn, fact.form, fact.filed, fact.end))
        return [by_end[end] for end in sorted(by_end)]

    def _find_years(self) -> list[Year]:
        """Group the reports into fiscal years. Each year starts the day after the last 10-K."""
        years: list[Year] = []
        for report in self.reports:
            if not years or years[-1].annual:
                start = years[-1].annual.end + timedelta(days=1) if years else None
                if start is None or (report.end - start).days > LONGEST_YEAR:
                    start = self._first_day(report)
                years.append(Year(start))
            if report.form == "10-K":
                years[-1].annual = report
            else:
                years[-1].quarters.append(report)
        return years

    def _first_day(self, report: Report) -> date:
        """The first day of the longest period up to a year that this report covers."""
        starts = [
            fact.start
            for (accn, _), facts in self.by_report.items()
            if accn == report.accn
            for fact in facts
            if fact.start and near(fact.end, report.end)
            if (fact.end - fact.start).days <= LONGEST_YEAR
        ]
        length = 364 if report.form == "10-K" else 90
        return min(starts, default=report.end - timedelta(days=length))

    # --- finding one tagged number in one report ---

    def _in_report(self, report: Report, tag: str, unit: str, start: date | None) -> Fact | None:
        """The report's own number for its own period, never a comparative from a year before."""
        for fact in self.by_report.get((report.accn, tag), []):
            if fact.unit != unit or not near(fact.end, report.end):
                continue
            if (start is None) != (fact.start is None):
                continue
            if start is None or near(fact.start, start):
                return fact
        return None

    def _is_partial(self, tag: str, better: str, when: date) -> bool:
        """True if, within two years of this date, one report shows both tags with different
        amounts for the same period. The lower tag is then only a part of the figure."""
        if (tag, better) not in self._apart:
            self._apart[tag, better] = [
                end
                for (name, unit, start, end), facts in list(self.by_period.items())
                if name == tag
                for other in self.by_period.get((better, unit, start, end), [])
                if other.accn == facts[0].accn and self._differ(facts[0].value, other.value)
            ]
        return any(abs((end - when).days) <= PARTIAL_WINDOW for end in self._apart[tag, better])

    def _differ(self, a: float, b: float) -> bool:
        return abs(a - b) > self.partial_share * max(abs(a), abs(b))

    def _usable_tags(self, concept: str, when: date) -> tuple[list[str], list[str]]:
        """Split a concept's tags into those we may use and those known to be only a part."""
        good, partial = [], []
        for tag in self.concepts[concept]["tags"]:
            is_part = any(self._is_partial(tag, better, when) for better in good)
            (partial if is_part else good).append(tag)
        return good, partial

    # --- figures ---

    def balance(self, concept: str, report: Report) -> Figure:
        """A figure from the balance sheet of one report."""
        tags, _ = self._usable_tags(concept, report.end)
        for tag in tags:
            if fact := self._in_report(report, tag, "USD", None):
                return self._reported(concept, "balance", report.end, fact)
        return self._balance_fallback(concept, report)

    def _balance_fallback(self, concept: str, report: Report) -> Figure:
        """Work out equity or liabilities when a report has no total of its own."""

        def get(tag: str) -> Fact | None:
            return self._in_report(report, tag, "USD", None)

        parent, minority = get("StockholdersEquity"), get("MinorityInterest")
        if concept == "equity_total" and parent:
            if minority:
                return self._worked_out(
                    concept, "balance", report.end, parent.value + minority.value,
                    (parent, minority), "shareholders' equity plus minority interests",
                )  # fmt: skip
            note = "no minority interest tagged, so total equity is shareholders' equity"
            return replace(self._reported(concept, "balance", report.end, parent), note=note)
        both = self._in_report(
            report, "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
            "USD", None,
        )  # fmt: skip
        if concept == "equity_parent" and both:
            if minority:
                return self._worked_out(
                    concept, "balance", report.end, both.value - minority.value,
                    (both, minority), "total equity less minority interests",
                )  # fmt: skip
            note = "no minority interest tagged, so shareholders' equity is total equity"
            return replace(self._reported(concept, "balance", report.end, both), note=note)
        if concept == "liabilities":
            assets, equity = get("Assets"), self.balance("equity_total", report)
            if assets and equity.value is not None:
                between = self.temporary_equity(report)
                value = assets.value - equity.value - sum(fact.value for fact in between)
                note = "assets less equity; the report tags no total for liabilities"
                return self._worked_out(
                    concept, "balance", report.end, value, (assets, *equity.sources, *between), note
                )
        return self._missing(concept, "balance", report.end, "no usable tag in this report")

    def temporary_equity(self, report: Report) -> tuple[Fact, ...]:
        """Redeemable interests that sit between liabilities and equity, if any are tagged."""
        for tag in TEMPORARY_EQUITY:
            if fact := self._in_report(report, tag, "USD", None):
                return (fact,)
        return ()

    def year_to_date(self, concept: str, year: Year, report: Report) -> Figure:
        """The amount from the first day of the fiscal year to the report's date."""
        period = "year" if report is year.annual else "year to date"
        return self._flow(concept, period, report, year.first_day)

    def quarter(self, concept: str, year: Year, number: int) -> Figure:
        """One quarter, printed in the report or worked out from two reports. number is 1 to 4."""
        reports = year.reports
        if number > len(reports) or (number == 4 and len(year.quarters) != 3):
            end = reports[-1].end if reports else year.first_day
            return self._missing(concept, "quarter", end, f"no report for quarter {number}")
        report = reports[number - 1]
        opening = year.first_day if number == 1 else reports[number - 2].end
        if (report.end - opening).days > LONGEST_QUARTER:
            note = "an earlier report of this year is not held, so this is not one quarter"
            return self._missing(concept, "quarter", report.end, note)
        if number == 1:
            return replace(self._flow(concept, "quarter", report, year.first_day), period="quarter")
        before = reports[number - 2]
        start = before.end + timedelta(days=1)
        printed = self._flow(concept, "quarter", report, start)
        so_far = self._flow(concept, "quarter", report, year.first_day)
        if so_far.value is not None and printed.tag != so_far.tag:
            # A small disclosure under another tag must not pass for the figure.
            printed = self._flow(concept, "quarter", report, start, so_far.tag)
        if printed.value is not None:
            return printed
        if not self.concepts[concept].get("additive", True):
            note = "not printed, and quarters of this figure do not add up to the year"
            return self._missing(concept, "quarter", report.end, note)
        return self._subtract(concept, year, report, before)

    def _subtract(self, concept: str, year: Year, report: Report, before: Report) -> Figure:
        """Year to date less the previous year to date, with the same tags on both sides."""
        now = self._flow(concept, "quarter", report, year.first_day)
        then = self._flow(concept, "quarter", before, year.first_day)
        if now.value is None or then.value is None:
            return self._missing(concept, "quarter", report.end, "a year-to-date figure is missing")
        if now.tag != then.tag:
            # A 10-K may print the same amount under two tags. Use the one both reports share.
            shared = self._flow(concept, "quarter", report, year.first_day, then.tag)
            now = shared if shared.value is not None else now
        if now.tag != then.tag:
            note = f"the tag changed within the year, from {then.tag} to {now.tag}"
            return self._missing(concept, "quarter", report.end, note)
        if self._new_basis(report, now, year) and not self._new_basis(before, then, year):
            note = f"the report to {report.end} restates last year, so the two bases differ"
            return self._missing(concept, "quarter", report.end, note)
        length = "the year" if report is year.annual else "year to date"
        return self._worked_out(
            concept, "quarter", report.end, now.value - then.value,
            (*now.sources, *then.sources), f"{length} less the figure to {before.end}",
        )  # fmt: skip

    def _new_basis(self, report: Report, figure: Figure, year: Year) -> bool:
        """True if this report shows last year's amount differently from how it was first shown.

        That happens after a sale or spin-off: the sold business is taken out of both years.
        """
        for used in figure.sources:
            for fact in self.by_report[report.accn, used.tag]:
                if (
                    fact.start
                    and fact.unit == used.unit
                    and near(fact.end, report.end - timedelta(days=364))
                    and near(fact.start, year.first_day - timedelta(days=364))
                ):
                    first = self.by_period[fact.tag, fact.unit, fact.start, fact.end][0]
                    if beyond_rounding(first.value, fact.value):
                        return True
        return False

    def _flow(
        self, concept: str, period: str, report: Report, start: date, only_tag: str = ""
    ) -> Figure:
        unit = self.concepts[concept].get("unit", "USD")
        tags, partial = self._usable_tags(concept, report.end)
        for tag in tags:
            if only_tag and tag != only_tag:
                continue
            if fact := self._in_report(report, tag, unit, start):
                return self._reported(concept, period, report.end, fact)
        if only_tag:
            return self._missing(concept, period, report.end, f"{only_tag} is not in this report")
        if concept in ("net_income_total", "net_income_parent"):
            return self._income_fallback(concept, period, report, start)
        only = [tag for tag in partial if self._in_report(report, tag, unit, start)]
        note = f"only {only[0]}, which is just a part here" if only else "no usable tag"
        return self._missing(concept, period, report.end, note)

    def _income_fallback(self, concept: str, period: str, report: Report, start: date) -> Figure:
        """Work out one kind of net income from the other when only one is tagged."""

        def get(tag: str) -> Fact | None:
            return self._in_report(report, tag, "USD", start)

        total, parent = get("ProfitLoss"), get("NetIncomeLoss")
        minority = tuple(fact for tag in (MINORITY_INCOME, REDEEMABLE_INCOME) if (fact := get(tag)))
        has_minority = minority or self._in_report(report, "MinorityInterest", "USD", None)
        end = report.end
        if concept == "net_income_total" and parent:
            if minority:
                value = parent.value + sum(fact.value for fact in minority)
                note = "shareholders' net income plus the minority share"
                return self._worked_out(concept, period, end, value, (parent, *minority), note)
            if not has_minority:
                note = "no minority interest tagged, so both net incomes are the same"
                return replace(self._reported(concept, period, end, parent), note=note)
        if concept == "net_income_parent":
            if total and minority:
                value = total.value - sum(fact.value for fact in minority)
                note = "total net income less the minority share"
                return self._worked_out(concept, period, end, value, (total, *minority), note)
            if total and not has_minority:
                note = "no minority interest tagged, so both net incomes are the same"
                return replace(self._reported(concept, period, end, total), note=note)
            if common := get(TO_COMMON):
                note = "net income to common shares; preferred dividends, if any, are already off"
                return replace(self._reported(concept, period, end, common), note=note)
        return self._missing(concept, period, end, "no usable tag")

    # --- building the answer ---

    def _reported(self, concept: str, period: str, end: date, fact: Fact) -> Figure:
        """A printed number, with a later restatement beside it if there is one."""
        last = self.by_period[fact.tag, fact.unit, fact.start, fact.end][-1]
        restated = last.value if beyond_rounding(last.value, fact.value) else None
        return Figure(concept, period, end, fact.value, "reported", (fact,), "", restated)

    @staticmethod
    def _worked_out(concept, period, end, value, sources, note) -> Figure:
        return Figure(concept, period, end, value, "worked out", tuple(sources), note)

    @staticmethod
    def _missing(concept: str, period: str, end: date, note: str) -> Figure:
        return Figure(concept, period, end, None, "missing", (), note)

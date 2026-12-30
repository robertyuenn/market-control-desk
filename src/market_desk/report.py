"""Writes what a person reads: the status file, and tables of figures and checks."""

import csv
from collections import Counter
from datetime import date
from pathlib import Path

from market_desk.daily import AMBER, GREEN, RED, RunResult
from market_desk.figures import Fact, Figure, Filings, make_facts
from market_desk.links import filing_link
from market_desk.sec_load import newest_report
from market_desk.sessions import EARLY_CLOSE, close_time
from market_desk.settings import Company, concepts_for
from market_desk.statement_checks import CHECKS, Result, StatementChecks
from market_desk.store import Store

SAMPLE_WARNING = "SAMPLE PRICES. Every price below is invented. This is not market data."
SHOWN_DAYS = 15


def write_whole(path: Path, text: str) -> None:
    """Replace a file in one step, so that nobody ever reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def write_table(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with part.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    part.replace(path)


def _source_text(fact: Fact) -> str:
    start = f"{fact.start} to " if fact.start else ""
    return f"{fact.tag} {start}{fact.end} = {fact.value:.12g} ({fact.accn}, filed {fact.filed})"


class CompanyReport:
    """The figures and checks of one company."""

    def __init__(self, store: Store, company: Company, concepts: dict, settings: dict, today: date):
        concepts = concepts_for(company.ticker, concepts)
        self.company, self.concepts = company, concepts
        self.filings = Filings(
            make_facts(store.facts(company.cik)), concepts, settings["checks"]["partial_tag_share"]
        )
        newest = newest_report(store.filings(company.cik))
        known = {report.accn for report in self.filings.reports}
        waiting = None
        if newest and newest[0] not in known:
            waiting = f"{newest[1]} for {newest[3]} was filed on {newest[2]}"
        checks = StatementChecks(
            company.ticker, self.filings, settings["checks"], settings["facts"]["check_from"],
            deep=company.layer == "research",
        )  # fmt: skip
        self.results: list[Result] = checks.run(today, waiting)
        self.waiting = waiting

    def latest(self) -> list[Figure]:
        """Balances, year-to-date amounts and the last quarter from the newest report."""
        if not self.filings.years:
            return []
        year = self.filings.years[-1]
        report = year.reports[-1]
        figures = []
        for concept, rule in self.concepts.items():
            if rule["kind"] == "instant":
                figures.append(self.filings.balance(concept, report))
            else:
                figures.append(self.filings.year_to_date(concept, year, report))
                figures.append(self.filings.quarter(concept, year, len(year.reports)))
        return figures

    def history(self) -> list[Figure]:
        """Every quarter and every full year held."""
        figures = []
        for year in self.filings.years:
            for concept, rule in self.concepts.items():
                if rule["kind"] == "instant":
                    figures += [self.filings.balance(concept, report) for report in year.reports]
                    continue
                figures += [
                    self.filings.quarter(concept, year, number)
                    for number in range(1, len(year.reports) + 1)
                ]
                if year.annual:
                    figures.append(self.filings.year_to_date(concept, year, year.annual))
        return figures


def _latest_flags(one: CompanyReport) -> list[str]:
    """The checks that flag the newest report, or say that it is late or waiting."""
    if not one.filings.reports:
        return ["stale"]
    last = one.filings.reports[-1].end
    return [r.check for r in one.results if r.status == "flag" and r.end >= last]


def write_tables(folder: Path, reports: list[CompanyReport]) -> dict[str, int]:
    """Write figures.csv, checks.csv and coverage.csv. Count the flags on the newest reports."""
    figures, checks, coverage = [], [], []
    for one in reports:
        company = one.company
        for figure in one.history():
            links = {filing_link(company.cik, fact.accn): None for fact in figure.sources}
            figures.append([
                company.ticker, figure.concept, figure.period, figure.end,
                "" if figure.value is None else f"{figure.value:.12g}", figure.how, figure.tag,
                figure.note, "" if figure.restated is None else f"{figure.restated:.12g}",
                " | ".join(_source_text(fact) for fact in figure.sources), " ".join(links),
            ])  # fmt: skip
        checks += [
            [r.ticker, r.check, r.end, r.status, r.detail,
             "" if r.difference is None else f"{r.difference:.12g}", r.accn]
            for r in one.results if r.status != "pass"
        ]  # fmt: skip
        coverage.append(_coverage_row(one))
    write_table(
        folder / "figures.csv",
        ["ticker", "figure", "period", "end", "value", "how", "tag", "note", "restated_to",
         "sources", "links"],
        figures,
    )  # fmt: skip
    write_table(
        folder / "checks.csv",
        ["ticker", "check", "period_end", "status", "detail", "difference_usd", "accession"],
        checks,
    )
    write_table(
        folder / "coverage.csv",
        ["ticker", "company", "latest_report", "period_end", "filed", "found", "worked_out",
         "missing", "missing_figures", "flags_latest_report", "flag_types", "waiting", "link"],
        coverage,
    )  # fmt: skip
    return Counter(name for one in reports for name in _latest_flags(one))


def _coverage_row(one: CompanyReport) -> list:
    last = one.filings.reports[-1] if one.filings.reports else None
    latest = [figure for figure in one.latest() if figure.period != "quarter"]
    how = Counter(figure.how for figure in latest)
    missing = [figure.concept for figure in latest if figure.value is None]
    flags = _latest_flags(one)
    return [
        one.company.ticker, one.company.name, last.form if last else "none",
        last.end if last else "", last.filed if last else "", how["reported"], how["worked out"],
        how["missing"], " ".join(missing), len(flags), " ".join(dict.fromkeys(flags)),
        one.waiting or "", filing_link(one.company.cik, last.accn) if last else "",
    ]  # fmt: skip


RUN_WORDS = {
    GREEN: "The run completed. Nothing in it needs a look",
    AMBER: "The run completed. Something in it needs a look",
    RED: "The run did not complete properly",
}


def break_words(open_breaks: int | None) -> str:
    """Said beside the state of the run, because a run can be green with work left to do."""
    if open_breaks is None:
        return "No portfolio day is booked yet"
    if not open_breaks:
        return "No open breaks"
    return f"{open_breaks} open break{'s' if open_breaks > 1 else ''} to clear"


def status_text(
    result: RunResult, flags: dict[str, int], statuses: dict, open_breaks: int | None = None
) -> str:
    """The plain status page. The first line says how the run went, the second what is left."""
    colour = result.colour
    lines = [f"STATUS: {colour.upper()}. {RUN_WORDS[colour]}."]
    lines.append(f"BREAKS: {break_words(open_breaks)}.")
    if result.source == "sample":
        lines.append(SAMPLE_WARNING)
    lines += [
        "",
        f"Run at            {result.now:%Y-%m-%d %H:%M %Z}",
        f"Price source      {result.source}",
        f"Latest full day   {result.target}"
        + (" (a short day)" if close_time(result.target) == EARLY_CLOSE else ""),
        f"Days worked on    {len(result.days)}"
        f" ({sum(day.timing == 'caught up' for day in result.days)} caught up late)",
        f"Price corrections {result.price_corrections}",
    ]
    if result.not_ready:
        lines += ["", f"NOT READY YET: {result.not_ready} The next run asks again."]
    if result.problems:
        lines += ["", "PROBLEMS", *(f"  {problem}" for problem in result.problems)]
    if result.unfinished:
        names = ", ".join(result.unfinished)
        lines += ["", f"An earlier run did not finish: {names}. Its work was picked up again."]
    troubled = [day for day in result.days if day.colour != GREEN]
    if troubled:
        lines += ["", "DAYS THAT NEED A LOOK"]
        for day in troubled[-SHOWN_DAYS:]:
            lines += [f"  {day.day} {day.colour.upper()}", *(f"    {why}" for why in day.reasons)]
        if len(troubled) > SHOWN_DAYS:
            lines.append(f"  and {len(troubled) - SHOWN_DAYS} earlier days")
    still_red = sorted(day for day, status in statuses.items() if status[0] == RED)
    lines += ["", f"Days still red    {len(still_red)}"]
    lines += _sec_lines(result, flags)
    return "\n".join(lines) + "\n"


def console_text(result: RunResult, open_breaks: int | None, gap: float) -> str:
    """What the screen shows on real prices: counts and shares only, never a price or an amount.

    The screen may be read by an AI assistant, and real prices do not belong there. The full status
    page stays in a file.
    """
    amber = sum(day.colour == AMBER for day in result.days)
    return "\n".join([
        f"STATUS: {result.colour.upper()}. {RUN_WORDS[result.colour]}.",
        f"BREAKS: {break_words(open_breaks)}. The desk's P&L is {gap:+.3%} of the book away.",
        f"Latest full day {result.target}. Days worked on {len(result.days)}, amber {amber},"
        f" problems {len(result.problems)}, closes corrected {result.price_corrections}.",
        "Real prices are not shown here. Read status.txt and desk.html in output/.",
    ])  # fmt: skip


def _sec_lines(result: RunResult, flags: dict[str, int]) -> list[str]:
    if result.news is None:
        return ["", "SEC data was not refreshed in this run."]
    news = result.news
    lines = ["", f"SEC: numbers loaded for {len(news.refreshed)} companies"]
    lines += [f"  new {filing[1]:8} {who:5} filed {filing[2]}" for who, filing in news.new_filings]
    if news.changes:
        lines.append(f"  {len(news.changes)} figures already held were changed by the SEC data")
    lines += [f"  waiting  {who:5} {what}: numbers not published yet" for who, what in news.waiting]
    if flags:
        lines += ["", "STATEMENT CHECKS: flags on the newest reports (all flags are in checks.csv)"]
        lines += [f"  {flags[name]:4}  {CHECKS[name]}" for name in CHECKS if name in flags]
    return lines

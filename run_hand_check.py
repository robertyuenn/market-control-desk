"""Compare the desk's figures with numbers read by hand from the companies' own documents.

The printed numbers are in docs/hand-check.csv, with a link to each document. Run this again after
any change to the tag rules. It needs the SEC data that run_daily.py has loaded.
"""

import csv
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from market_desk.figures import Figure, Filings, make_facts  # noqa: E402
from market_desk.settings import concepts_for, load_companies, load_concepts  # noqa: E402
from market_desk.store import Store  # noqa: E402


def find(book: Filings, concept: str, period: str, end: date) -> Figure | None:
    """The desk's figure for one printed number."""
    for year in book.years:
        for number, report in enumerate(year.reports, start=1):
            if report.end == end:
                if period == "balance":
                    return book.balance(concept, report)
                if period == "quarter":
                    return book.quarter(concept, year, number)
                return book.year_to_date(concept, year, report)
    return None


def main(source: str = "sample") -> int:
    store = Store(ROOT / "data" / source / "desk.sqlite", source)
    companies, concepts = {one.ticker: one for one in load_companies()}, load_concepts()
    wrong = 0
    with (ROOT / "docs" / "hand-check.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        company = companies[row["ticker"]]
        rules = concepts_for(company.ticker, concepts)
        book = Filings(make_facts(store.facts(company.cik)), rules)
        figure = find(book, row["figure"], row["period"], date.fromisoformat(row["period_end"]))
        printed = float(row["printed_usd_million"])
        decimals = len(row["printed_usd_million"].partition(".")[2])
        held = figure.value / 1e6 if figure and figure.value is not None else None
        agrees = held is not None and round(held, decimals) == printed
        wrong += not agrees
        print(
            f"{'agrees' if agrees else 'DIFFERS':8}{row['ticker']:6}{row['period_end']}  "
            f"{row['figure']:21}{row['period']:13}{printed:>13,.3f}"
            f"  {'missing' if held is None else f'{held:,.3f}':>13}"
            f"  {figure.how if figure else 'missing':11}{row['read_from']}"
        )
    print(
        f"\n{len(rows) - wrong} of {len(rows)} agree, {len({r['ticker'] for r in rows})} companies"
    )
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:2]))

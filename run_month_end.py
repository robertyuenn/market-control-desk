"""Writes the month-end report as a PDF, from the tables of the last daily run.

    .venv/bin/python run_month_end.py --source sample                    the last full month
    .venv/bin/python run_month_end.py --source sample --month 2026-10

The report of real prices is private. This program prints no amounts.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from market_desk.book import Ledger  # noqa: E402
from market_desk.errors import DeskError  # noqa: E402
from market_desk.month_end import last_full_month, read_month  # noqa: E402
from market_desk.month_pdf import write_pdf  # noqa: E402
from market_desk.portfolio import known_books  # noqa: E402
from market_desk.settings import ROOT  # noqa: E402
from market_desk.store import Store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the month-end report.")
    parser.add_argument("--source", choices=["sample", "massive"], required=True)
    parser.add_argument("--month", help="for example 2026-11; otherwise the last full month")
    options = parser.parse_args()
    folder = ROOT / "output" / options.source
    database = ROOT / "data" / options.source / "desk.sqlite"
    if not database.exists():
        print("Do a daily run first.", file=sys.stderr)
        return 1
    store = Store(database, options.source)
    try:
        month = options.month or last_full_month(folder)
        name = list(known_books(store))[-1][0]
        numbers = read_month(folder, Ledger(store, name), store.day_statuses(), month)
        path = folder / f"month-end-{month}.pdf"
        write_pdf(path, numbers, options.source)
    except DeskError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        store.close()
    print(f"Wrote {path.relative_to(ROOT)}. The commentary in it is blank for you to write.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

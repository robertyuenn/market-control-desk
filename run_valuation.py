"""Writes the valuation workbook of the five research companies, with every assumption blank.

    .venv/bin/python run_valuation.py

It uses the SEC figures of the last run and the AFFO lines in config/. It makes
output/valuation/valuation.xlsx, and refuses to replace one that somebody has begun to fill in.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from market_desk.affo import QUARTER_END, load_items  # noqa: E402
from market_desk.errors import DeskError  # noqa: E402
from market_desk.settings import ROOT  # noqa: E402
from market_desk.workbook import write_workbook  # noqa: E402


def last_four_quarters(figures: Path, names: set[str]) -> list[tuple]:
    """(ticker, quarter end, USD, link) of revenue. The SEC figures are the same for any prices."""
    found: dict[str, list[tuple]] = {}
    with figures.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            wanted = (row["figure"], row["period"]) == ("revenue", "quarter")
            if wanted and row["ticker"] in names and row["value"] and row["end"] <= QUARTER_END:
                link = row["links"].split(" ")[0]
                found.setdefault(row["ticker"], []).append(
                    (row["ticker"], row["end"], float(row["value"]), link)
                )
    rows = [row for quarters in found.values() for row in sorted(quarters)[-4:]]
    if len(rows) != 4 * len(names) or any(end < "2025-12-01" for _, end, *_ in rows):
        raise DeskError("Four quarters of revenue are not held for every research company.")
    return rows


def main() -> int:
    figures = [ROOT / "output" / name / "figures.csv" for name in ("sample", "massive")]
    held = next((path for path in figures if path.exists()), None)
    if held is None:
        print("Run ./demo.sh first: the workbook needs the SEC figures.", file=sys.stderr)
        return 1
    affo, inputs = load_items("affo"), load_items("valuation")
    path = ROOT / "output" / "valuation" / "valuation.xlsx"
    try:
        revenue = last_four_quarters(held, {item.ticker for item in affo})
        write_workbook(path, affo, inputs, revenue)
    except DeskError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Wrote {path.relative_to(ROOT)}. Every assumption in it is blank.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

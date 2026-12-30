"""Compares closes that a person copied from the exchanges with the closes the desk holds.

Optional: nothing waits for it.

    .venv/bin/python run_compare_closes.py

Fill in data/massive/official_closes.csv first, with the header ticker,day,close. It prints counts
and percentages only, never a price, and changes nothing.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from market_desk.compare import compare  # noqa: E402
from market_desk.portfolio import load_plan  # noqa: E402
from market_desk.settings import ROOT  # noqa: E402
from market_desk.store import Store  # noqa: E402


def main() -> int:
    folder = ROOT / "data" / "massive"
    typed = folder / "official_closes.csv"
    if not typed.exists() or not (folder / "desk.sqlite").exists():
        print(f"Needs {typed.relative_to(ROOT)} and a first load of real prices.")
        return 1
    with typed.open(encoding="utf-8", newline="") as file:
        rows = [(row["ticker"], row["day"], float(row["close"])) for row in csv.DictReader(file)]
    store = Store(folder / "desk.sqlite", "massive")
    held = {(who, day): store.prices_on(day).get(who, (None,))[0] for who, day, _ in rows}
    store.close()
    print("\n".join(compare(rows, held, load_plan().rules["limits"]["close_share"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

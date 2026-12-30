"""Measures the checks on many invented markets, each three months long.

    .venv/bin/python run_measure.py            the 300 markets that are reported
    .venv/bin/python run_measure.py --tuning   other markets, for trying out limits

The limits were set before the reported markets were looked at. Writes docs/detection-results.md.
"""

import argparse
import random
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from market_desk.book import Ledger  # noqa: E402
from market_desk.breaks import NAMES  # noqa: E402
from market_desk.planting import AnswerKey  # noqa: E402
from market_desk.portfolio import advance, load_plan  # noqa: E402
from market_desk.prices import SampleSource  # noqa: E402
from market_desk.score import mark, scorecard  # noqa: E402
from market_desk.sessions import NEW_YORK, sessions  # noqa: E402
from market_desk.settings import ROOT  # noqa: E402
from market_desk.store import Store  # noqa: E402

FIRST, LAST = date(2026, 10, 1), date(2026, 12, 29)
REPORTED, TUNING = range(5001, 5301), range(1, 101)
SPLITS = (2.0, 3.0, 1.5, 0.1)
SUMMED = ("planted", "found", "found_later_than_first_day", "side_effects", "false_alarms",
          "planted_usd", "missed_usd")  # fmt: skip


def one_market(seed: int) -> list[dict]:
    """Three months with two splits, far more than in real life, so that check 8 is tested."""
    plan = load_plan()
    names = sorted(plan.portfolio["amounts"])
    dice = random.Random(f"splits {seed}")
    days = sessions(FIRST, LAST)
    splits = {(who, dice.choice(days[5:-15])): dice.choice(SPLITS) for who in dice.sample(names, 2)}
    source = SampleSource(seed=f"{seed} ", since=days[0], splits=splits)
    with tempfile.TemporaryDirectory() as folder:
        store = Store(Path(folder) / "desk.sqlite", "sample")
        key = AnswerKey(Path(folder) / "key.sqlite", str(seed))
        for bar in source.bars(names, days):
            store.save_price(bar.symbol, str(bar.day), bar.close, bar.volume, "m")
        for action in source.actions(names, FIRST, LAST):
            store.save_action(action.symbol, str(action.day), action.kind, action.amount, "m")
        evening = datetime(LAST.year, LAST.month, LAST.day, 21, tzinfo=NEW_YORK)
        advance(store, key, plan, evening, LAST, "m")
        rows = scorecard(*mark(Ledger(store, plan.name), key))
        store.close()
        key.close()
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the checks on invented markets.")
    parser.add_argument("--tuning", action="store_true")
    options = parser.parse_args()
    seeds = TUNING if options.tuning else REPORTED
    totals: dict[int, Counter] = defaultdict(Counter)
    with Pool(6) as pool:
        for rows in pool.imap_unordered(one_market, seeds, chunksize=5):
            for row in rows:
                totals[row["check"]].update({name: row[name] for name in SUMMED})
    text = _table(totals, len(seeds))
    print(text)
    if not options.tuning:
        (ROOT / "docs" / "detection-results.md").write_text(text, encoding="utf-8")


def _table(totals: dict[int, Counter], markets: int) -> str:
    plan = load_plan()
    days = len(sessions(FIRST, LAST))
    lines = [
        "# What the checks find",
        "",
        f"Written by `run_measure.py`. {markets} invented markets of {days} trading days each,"
        f" rules version {plan.rules['version']}, count {plan.name}.",
        "",
        "| Check | Planted | Found | Found % | Only later than the first day | Side effects"
        " | False alarms | Planted USD | Missed USD |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for number, name in NAMES.items():
        row = totals[number]
        share = f"{100 * row['found'] / row['planted']:.1f}" if row["planted"] else "n/a"
        counts = (row[name] for name in SUMMED[2:])
        lines.append(
            f"| {number}. {name} | {row['planted']:,} | {row['found']:,} | {share} | "
            + " | ".join(f"{count:,.0f}" for count in counts)
            + " |"
        )
    lines += [
        "",
        "Planted and missed USD add up the largest effect of each error on the desk's value or its"
        " P&L.",
        "",
        "**How to read this.** The high numbers are mostly built in. The same author wrote the"
        " market, the errors and the checks; both records come from the same trades; and an error"
        " touches one share at a time. The table shows that the parts work together. It does not"
        " show how the checks would do on a real desk.",
        "",
        "- Missed errors are small by nature: a close inside the 0.2% limit, or a trade price one"
        " cent off.",
        "- A stale close is found only once the real price has moved by more than 0.1%.",
        "- False alarms in check 6 are honest price differences above the limit. Their number was"
        " chosen in rules.toml, so it says nothing about real price sources.",
        "- Check 10 looks for anything the other checks do not explain. Nothing is planted for it.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()

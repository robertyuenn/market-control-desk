"""Run the desk once. Safe to run at any time and as often as you like.

    .venv/bin/python run_daily.py --source sample     invented prices, no key needed
    .venv/bin/python run_daily.py --source massive    real prices, needs the key in .env

The exit code is 0 for green or amber and 1 for red, so a scheduler can see a failure.
"""

import argparse
import fcntl
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from market_desk.book_report import BookSummary, write_book  # noqa: E402
from market_desk.daily import RED, DailyRun  # noqa: E402
from market_desk.errors import DeskError  # noqa: E402
from market_desk.page import write_failed_page, write_page  # noqa: E402
from market_desk.planting import AnswerKey  # noqa: E402
from market_desk.portfolio import advance, check_names, load_plan  # noqa: E402
from market_desk.prices import open_source  # noqa: E402
from market_desk.report import (  # noqa: E402
    CompanyReport,
    console_text,
    status_text,
    write_tables,
    write_whole,
)
from market_desk.sec_client import SecClient  # noqa: E402
from market_desk.sessions import NEW_YORK  # noqa: E402
from market_desk.settings import ROOT, load_companies, load_concepts, load_settings  # noqa: E402
from market_desk.store import Store  # noqa: E402


def work(source_name: str, now: datetime, with_sec: bool) -> int:
    """Do one run and write the output files. Return the exit code."""
    data, output = ROOT / "data" / source_name, ROOT / "output" / source_name
    companies, concepts, settings = load_companies(), load_concepts(), load_settings()
    store = Store(data / "desk.sqlite", source_name)
    source = open_source(source_name, ROOT / ".env")
    client = SecClient(ROOT / "data" / "sec") if with_sec else None
    tags = {tag for rule in concepts.values() for tag in rule["tags"]}
    plan = load_plan()
    check_names(plan, {company.ticker for company in companies})
    held = plan.portfolio["amounts"]
    result = DailyRun(store, source, companies, settings, now, client, tags, print, held).go()

    flags: dict[str, int] = {}
    if with_sec:
        today = now.astimezone(NEW_YORK).date()
        reports = [CompanyReport(store, one, concepts, settings, today) for one in companies]
        flags = write_tables(output, reports)
    # The answer key is a file of its own. On sample prices its seed is fixed, so that everybody
    # sees the same demo; on real prices it is random and nobody knows it.
    key = AnswerKey(data / "answer_key.sqlite", "sample" if source_name == "sample" else None)
    summary = BookSummary([])
    try:
        book = advance(store, key, plan, now, result.target, result.run)
        summary, waiting = write_book(output, store, key, book), book.waiting
    except DeskError as error:
        result.problems.append(f"Portfolio: {error}")
        store.log(result.run, now.isoformat(timespec="seconds"), "problem", str(error))
        waiting = f"The portfolio stopped: {error}"
    key.close()

    text = status_text(result, flags, store.day_statuses(), summary.open_breaks)
    text += "\n".join([*summary.lines, ""])
    write_whole(output / "status.txt", text)
    write_page(output, result, companies, store.day_statuses(), waiting)
    if source_name != "sample":
        text = console_text(result, summary.open_breaks, summary.gap)
    print(text + f"\nData fingerprint  {store.fingerprint()}")
    store.close()
    return 1 if result.colour == RED else 0


def safe_error(error: Exception, source: str) -> str:
    """For the screen: an error can name a price, so amounts are blanked out."""
    said = re.sub(r"\d[\d,]*\.\d+", "#", str(error)) if isinstance(error, DeskError) else ""
    return f"STATUS: RED. {type(error).__name__}. {said} Read output/{source}/status.txt."


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the market control desk once.")
    parser.add_argument("--source", choices=["sample", "massive"], required=True)
    parser.add_argument("--no-sec", action="store_true", help="skip the SEC part")
    parser.add_argument("--at", help="pretend it is this New York time, e.g. 2026-12-29T21:00")
    options = parser.parse_args()
    if options.at and options.source != "sample":
        parser.error("--at is for tests with sample prices only")
    now = datetime.now(NEW_YORK)
    if options.at:
        now = datetime.fromisoformat(options.at).replace(tzinfo=NEW_YORK)

    folder = ROOT / "data" / options.source
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "run.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("Another run is still working. This one stops.", file=sys.stderr)
            return 1
        try:
            return work(options.source, now, not options.no_sec)
        except Exception as error:  # whatever happens, the status file must not stay green
            detail = str(error) if isinstance(error, DeskError) else traceback.format_exc()
            text = f"STATUS: RED\n\nThe run at {now:%Y-%m-%d %H:%M %Z} stopped.\n{detail}\n"
            output = ROOT / "output" / options.source
            write_whole(output / "status.txt", text)
            write_failed_page(output, options.source, f"{now:%Y-%m-%dT%H:%M%z}", detail)
            if options.source != "sample":
                text = safe_error(error, options.source)
            print(text, file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())

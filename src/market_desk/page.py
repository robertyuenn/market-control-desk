"""Writes desk.html, one page to open from the disk. It loads nothing from the internet.

Every number is read back from the CSV files of the same folder, so the page and the tables cannot
differ. The page holds prices and results made from them, so with real prices it is private.
"""

import csv
import re
from collections import Counter
from html import escape
from pathlib import Path

from market_desk.affo import LINK_STARTS, QUARTER_END, check_totals, load_items, one
from market_desk.daily import GREEN, RED, RunResult
from market_desk.report import RUN_WORDS, SAMPLE_WARNING, break_words, write_whole
from market_desk.settings import Company
from market_desk.statement_checks import CHECKS

HERE = Path(__file__).parent
CHART_DAYS, ALERT_DAYS, SHOWN = 60, 10, 15
LOOK = {"green": "good", "amber": "warning", "red": "critical"}
SHAPES = {"good": '<circle cx="7" cy="7" r="6"/>', "warning": '<path d="M7 1 13.5 13H.5Z"/>',
          "critical": '<path d="M1 1h12v12H1Z"/>'}  # fmt: skip
VALUATION = {
    "revenue": "Revenue",
    "net_income_parent": "Net income, own shareholders",
    "cash_from_operations": "Cash from operations",
    "capex": "Capital expenditure",
}


def write_page(
    folder: Path, result: RunResult, companies: list[Company], statuses: dict, portfolio: str
) -> None:
    """Build the page from the tables. statuses holds the colour and reasons of every day.

    portfolio is what stops the book, or nothing.
    """
    parts = [
        _today(result),
        _alerts(result, statuses, folder),
        _portfolio(folder, portfolio),
        _filings(folder, result.news is not None),
        _valuation(folder, companies),
    ]
    written = f"{result.now:%Y-%m-%dT%H:%M%z}"
    _write(folder, result.colour, result.source, written, parts, _breaks_line(folder))


def write_failed_page(folder: Path, source: str, written: str, detail: str) -> None:
    """A run that crashed must not leave yesterday's green page standing."""
    text = f"<h2>The run stopped</h2><div class='box'><pre>{escape(detail)}</pre></div>"
    _write(folder, RED, source, written, [text])


def _state(kind: str, words: str) -> str:
    """One line with a coloured shape. The words alone must be enough."""
    shape = f'<svg class="dot {kind}" viewBox="0 0 14 14" aria-hidden="true">{SHAPES[kind]}</svg>'
    return f'<p class="status">{shape}<span>{words}</span></p>'


def _breaks_line(folder: Path) -> str:
    """The run can be green while the two records still differ, so this has a line of its own."""
    days = _rows(folder / "daily_pnl.csv")
    if not days:
        return _state("warning", f"Breaks: {break_words(None)}")
    count = sum(row["status"] == "open" for row in _rows(folder / "breaks.csv"))
    gap = _usd(days[-1]["difference_usd"])
    return _state(
        "warning" if count else "good",
        f"Breaks: {break_words(count)}. On {days[-1]['day']} the desk's P&amp;L differed by"
        f' USD {gap}. <a href="#difference">See why</a>',
    )


def _write(
    folder: Path, colour: str, source: str, written: str, parts: list[str], breaks: str = ""
) -> None:
    run = _state(LOOK[colour], f"Run: {colour}. {RUN_WORDS[colour]}.")
    warning = "PRIVATE. Made from licensed prices. Do not publish or share this page."
    if source == "sample":
        warning = SAMPLE_WARNING
    script = (HERE / "page.js").read_text(encoding="utf-8")
    style = (HERE / "page.css").read_text(encoding="utf-8")
    write_whole(
        folder / "desk.html",
        f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Market control desk</title><style>{style}</style></head>
<body data-written="{escape(written)}"><main>
<div class="banner"><b>{escape(warning)}</b></div>
<div class="banner" id="old" hidden></div>
<h1>Market control desk</h1>
{run}{breaks}
<p class="soft">Written {escape(written[:16].replace("T", " "))}, New York time.
Simulated portfolio, no real money. Built with an AI assistant. Not investment advice.</p>
<nav><a href="#today">Today</a><a href="#alerts">Alerts</a><a href="#portfolio">Portfolio</a>
<a href="#filings">Filings</a><a href="#valuation">Valuation</a></nav>
{"".join(parts)}
</main><div id="tip" role="status"></div><script>{script}</script></body></html>
""",
    )


# --- small pieces ---


def _rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _table(header: list[str], rows: list[list[str]], numbers: set[int] = frozenset()) -> str:
    """rows hold ready HTML; use escape() for text from outside. numbers are right-aligned."""

    def cells(row: list[str], tag: str) -> str:
        return "".join(
            f"<{tag}{' class=n' if at in numbers else ''}>{cell}</{tag}>"
            for at, cell in enumerate(row)
        )

    body = "".join(f"<tr>{cells(row, 'td')}</tr>" for row in rows)
    return f"<div class=box><table><tr>{cells(header, 'th')}</tr>{body}</table></div>"


def _usd(text: str) -> str:
    amount = round(float(text))
    return f"{amount:+,}" if amount else "0"


def _tile(label: str, value: str, note: str = "") -> str:
    return f"<div class=tile>{label}<b>{value}</b><span class=soft>{note}</span></div>"


def _reason(text: str) -> str:
    """Safe text, with a link where it names a filing."""
    return re.sub(
        r"https://www\.sec\.gov/[\w/.-]+",
        lambda found: f'<a href="{found[0]}" rel="noreferrer">the filing</a>',
        escape(text),
    )


def _link(url: str, words: str) -> str:
    if not url.startswith(("https://www.sec.gov/", *LINK_STARTS)):
        return escape(words)
    return f'<a href="{escape(url)}" rel="noreferrer">{escape(words)}</a>'


# --- the five parts ---


def _today(result: RunResult) -> str:
    late = sum(day.timing == "caught up" for day in result.days)
    news = result.news
    sec = "skipped" if news is None else str(len(news.refreshed))
    new = "" if news is None else f"{len(news.new_filings)} new reports"
    return f"""<h2 id="today">Today</h2><div class="tiles">
{_tile("Latest full day", str(result.target), "newest day not out yet" if result.not_ready else "")}
{_tile("Days worked on", str(len(result.days)), f"{late} caught up late")}
{_tile("Closes corrected", str(result.price_corrections))}
{_tile("Companies loaded from the SEC", sec, new)}
</div>"""


def _alerts(result: RunResult, statuses: dict, folder: Path) -> str:
    items = [f"<li><b>Problem.</b> {escape(text)}</li>" for text in result.problems]
    if result.not_ready:
        items.append(f"<li><b>Not ready yet.</b> {escape(result.not_ready)}</li>")
    recent = sorted(statuses)[-ALERT_DAYS:]
    for day in sorted(statuses, reverse=True):
        colour, _, reasons = statuses[day]
        if colour == RED or (colour != GREEN and day in recent):
            why = "; ".join(_reason(reason) for reason in reasons)
            items.append(f"<li><b>{day}, {colour}.</b> {why}</li>")
    prices = f"<ul>{''.join(items)}</ul>" if items else f"<p>None in {ALERT_DAYS} days.</p>"

    coverage = _rows(folder / "coverage.csv")
    counts = Counter(flag for row in coverage for flag in row["flag_types"].split())
    who = {
        flag: ", ".join(row["ticker"] for row in coverage if flag in row["flag_types"].split())
        for flag in counts
    }
    flags = _table(
        ["Check on the newest report", "Companies", "Which"],
        [
            [escape(CHECKS[name]), str(counts[name]), escape(who[name])]
            for name in CHECKS
            if counts[name]
        ],
        {1},
    )
    return f"""<h2 id="alerts">Alerts</h2><h3>Prices and the run</h3>{prices}
<h3>Company reports</h3><p class="soft">A flag asks for an explanation. It is not proof of an
error. Details are in checks.csv.</p>{flags}"""


def _portfolio(folder: Path, waiting: str) -> str:
    note = f"<p>{escape(waiting)}</p>" if waiting else ""
    days = _rows(folder / "daily_pnl.csv")
    if not days:
        return f'<h2 id="portfolio">Portfolio</h2>{note or "<p>No day is booked yet.</p>"}'
    last = days[-1]
    kind = last["count"]
    days = [row for row in days if row["count"] == kind]
    label = "official count" if kind == "official" else "trial, nothing here counts"
    all_breaks = _rows(folder / "breaks.csv")
    still_open = [row for row in all_breaks if row["status"] == "open"]
    tiles = "".join([
        _tile("Independent P&amp;L", _usd(last["control_usd"]), "USD"),
        _tile("Reported by the desk", _usd(last["desk_reported_usd"]), "USD"),
        _tile("Difference", _usd(last["difference_usd"]), "USD"),
        _tile("Open breaks", str(len(still_open)), f"{len(all_breaks)} since the book opened"),
    ])  # fmt: skip
    causes = [name for name in last if name.startswith("control_") and name.endswith("_pnl_usd")]
    names = {"price": "Price moves", "trade": "New trades", "dividend": "Dividends and spin-offs",
             "fee": "Fees", "correction": "Corrections of earlier days"}  # fmt: skip
    cause_table = _table(
        ["Cause", "USD"],
        [[names[name.split("_")[1]], _usd(last[name])] for name in causes]
        + [["<b>Independent P&amp;L</b>", f"<b>{_usd(last['control_usd'])}</b>"]],
        {1},
    )
    open_table = (
        _table(
            ["Break", "Item", "First seen", "Days", "Effect, USD"],
            [
                [escape(row["name"]), escape(row["item"]), row["first_seen"], row["age_days"],
                 _usd(row["effect_usd"])]
                for row in sorted(still_open, key=lambda row: -abs(float(row["effect_usd"])))
            ],
            {3, 4},
        )
        if still_open
        else "<p>None.</p>"
    )  # fmt: skip
    shown = days[-CHART_DAYS:]
    day_table = _table(
        ["Day", "Done", "Independent", "Desk", "Difference"],
        [
            [row["day"], row["timing"], _usd(row["control_usd"]), _usd(row["desk_reported_usd"]),
             _usd(row["difference_usd"])]
            for row in reversed(shown)
        ],
        {2, 3, 4},
    )  # fmt: skip
    return f"""<h2 id="portfolio">Portfolio on {last["day"]}: {label}</h2>{note}
<div class="tiles">{tiles}</div>
<h3>Independent P&amp;L by day, USD</h3>{_chart(shown, "control_usd", "pnl")}
<h3>Desk less independent, USD</h3>
{_chart(shown, "difference_usd", "gap")}
<details><summary>The same {len(shown)} days as a table</summary>{day_table}</details>
<h3 id="difference">Why the desk differed on {last["day"]}</h3>{_difference(folder, last)}
<h3>Causes of the independent P&amp;L on {last["day"]}</h3>{cause_table}
<h3>Open breaks</h3>{open_table}
<h3>Score of the checks</h3>{_score(folder)}"""


def _difference(folder: Path, last: dict) -> str:
    """Every step from no difference to the total, in dollars and cents so that it adds up."""
    steps = [row for row in _rows(folder / "differences.csv") if row["day"] == last["day"]]
    if not steps:
        return "<p>The book opened on this day, so both sides are the same.</p>"

    def cents(text: str) -> str:
        return f"{float(text):+,.2f}" if float(text) else "0.00"

    rows = [
        [escape(row["state"]), escape(row["reason"]), escape(row["item"]),
         *(cents(row[name]) if row["state"] not in ("one day only", "left over") else ""
           for name in ("effect_day_before_usd", "effect_usd")),
         cents(row["part_of_difference_usd"])]
        for row in steps
    ]  # fmt: skip
    total = f"<b>{cents(last['difference_usd'])}</b>"
    rows.append(["<b>Total</b>", "Desk less independent", "", "", "", total])
    table = _table(
        ["", "Reason", "Item", "Day before", "Now", "Change"],
        rows,
        {3, 4, 5},
    )
    return f"""<p class="soft">In USD. Plus: the desk shows too much.
A difference counts on the day it appears, and
counts the other way on the day it goes. So a day can differ a lot with few breaks still
open.</p>{table}"""


def _score(folder: Path) -> str:
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in _rows(folder / "scorecard.csv"):
        groups.setdefault((row["count"], row["days_done"]), []).append(row)

    def total(rows: list[dict], name: str) -> int:
        return sum(int(row[name]) for row in rows)

    table = _table(
        ["Count", "Days done", "Days", "Planted", "Found", "False alarms", "Missed, USD"],
        [
            [kind, timing, rows[0]["number_of_days"], *(
                f"{total(rows, name):,}"
                for name in ("planted", "found", "false_alarms", "missed_usd")
            )]
            for (kind, timing), rows in groups.items()
        ],
        {2, 3, 4, 5, 6},
    )  # fmt: skip
    return f"""<p class="soft">Errors are planted at random and the checks never see the key. Errors
still running are left out. The four groups are never added together.</p>{table}"""


def _filings(folder: Path, refreshed: bool) -> str:
    coverage = [row for row in _rows(folder / "coverage.csv") if row["filed"]]
    coverage.sort(key=lambda row: (row["filed"], row["ticker"]), reverse=True)
    note = "" if refreshed else "<p>Not refreshed in this run; this is the last table held.</p>"
    if not coverage:
        return f'<h2 id="filings">Filings</h2>{note or "<p>None held.</p>"}'
    rows = [
        [f"<span class=date>{row['filed']}</span>", escape(row["ticker"]), escape(row["company"]),
         _link(row["link"], row["latest_report"]), f"<span class=date>{row['period_end']}</span>",
         row["missing"], row["flags_latest_report"]]
        for row in coverage
    ]  # fmt: skip
    header = ["Filed", "Ticker", "Company", "Report", "Period end", "Missing", "Flags"]
    return f"""<h2 id="filings">Filings</h2>{note}
<p class="soft">The newest annual or quarterly report whose numbers are held. Links open the SEC's
page.</p>{_table(header, rows[:SHOWN], {5, 6})}
<details><summary>The other {max(0, len(rows) - SHOWN)} companies</summary>
{_table(header, rows[SHOWN:], {5, 6})}</details>"""


def _valuation(folder: Path, companies: list[Company]) -> str:
    """SEC figures of the research companies side by side. No price, no rating, no view."""
    names = [company.ticker for company in companies if company.layer == "research"]
    latest: dict[tuple[str, str], dict] = {}
    for row in _rows(folder / "figures.csv"):
        if row["ticker"] in names and row["period"] == "year" and row["figure"] in VALUATION:
            latest[row["ticker"], row["figure"]] = row  # the rows are in order of time
    if not latest:
        none = '<h2 id="valuation">Valuation</h2><p>No SEC figures are held yet.</p>'
        return none + _affo(names)

    def cell(ticker: str, figure: str) -> str:
        row = latest.get((ticker, figure))
        if not row or not row["value"]:
            return "missing"
        value = f"{float(row['value']) / 1e6:,.0f}"
        return _link(row["links"].split(" ")[0], value)

    ends = {
        t: max((r["end"] for (who, _), r in latest.items() if who == t), default="") for t in names
    }
    rows = [
        [words, *(cell(ticker, figure) for ticker in names)] for figure, words in VALUATION.items()
    ]
    table = _table(
        ["USD million, last full year", *(f"{t}<br>{ends[t]}" for t in names)],
        rows,
        set(range(1, len(names) + 1)),
    )
    return f"""<h2 id="valuation">Valuation</h2>
<p>Five companies for deeper research. <b>The view and the conclusion are left blank on
purpose.</b></p>{table}
{_affo(names)}"""


def _affo(names: list[str]) -> str:
    """AFFO as each company printed it. The lines behind it are in the workbook."""
    items = load_items("affo")
    held = {item.ticker for item in items}
    fits = {name: all(c.fits for c in check_totals(items) if c.ticker == name) for name in names}

    def cell(name: str, part: str, look: str, divide: float) -> str:
        if name not in held:
            return "not filled in"
        item = one(items, name, part)
        return _link(item.link, format(item.value / divide, look))

    table = _table(
        [f"Quarter to {QUARTER_END}", *names],
        [
            ["AFFO, USD million", *(cell(name, "affo", ",.0f", 1000) for name in names)],
            ["AFFO for one share, USD", *(cell(name, "per_share", ".2f", 1) for name in names)],
            ["Lines add up to it", *("yes" if fits[name] else "<b>NO</b>" for name in names)],
        ],
        set(range(1, len(names) + 1)),
    )
    second = all(item.second_reader for item in items)
    read = "Read twice." if second else "<b>Read once, by an AI assistant. Not yet read twice.</b>"
    return f"""<h3>AFFO</h3><p class="soft">{read} AFFO is not in the SEC's structured data, and the
five companies define it in five ways, so do not compare the amounts without the lines behind them.
The workbook has every line with its link. AMT's release was read at nasdaq.com, because the
company's own site refused the reader.</p>{table}"""


# --- the chart ---


def _nice_step(span: float) -> float:
    """A round distance between grid lines, for about four of them."""
    power = 10 ** (len(str(int(span / 4))) - 1) if span >= 4 else 1
    return next(size * power for size in (1, 2, 5, 10) if span / (size * power) <= 5)


def _chart(days: list[dict], name: str, kind: str) -> str:
    """One column a day. The value shows on hover and focus, and stands in the table."""
    values = [float(row[name]) for row in days]
    low, high = min(0.0, *values), max(0.0, *values)
    step = _nice_step(max(high - low, 1.0))
    low, high = step * (low // step), step * -(-high // step)
    high = high if high > low else step
    width, height, left, top = 960, 220, 64, 10
    scale = (height - top - 28) / (high - low)
    slot = (width - left) / max(len(values), 20)
    thick = min(24.0, slot - 2)

    def y(value: float) -> float:
        return top + (high - value) * scale

    parts = []
    for number in range(round((high - low) / step) + 1):
        tick = low + number * step
        line = "zero" if tick == 0 else "grid"
        parts.append(
            f'<line class="{line}" x1="{left}" x2="{width}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>'
            f'<text x="{left - 8}" y="{y(tick) + 4:.1f}" text-anchor="end">{tick:,.0f}</text>'
        )
    every = max(1, len(values) // 6)
    for at, (row, value) in enumerate(zip(days, values, strict=True)):
        x = left + at * slot + (slot - thick) / 2
        parts.append(
            f'<rect class="hit" tabindex="0" x="{left + at * slot:.1f}" y="{top}"'
            f' width="{slot:.1f}" height="{height - top - 28}" data-day="{row["day"]}"'
            f' data-value="USD {value:+,.2f}" aria-label="{row["day"]}: USD {value:+,.0f}"/>'
            f'<path class="{kind}" pointer-events="none" d="{_column(x, thick, y(0), y(value))}"/>'
        )
        if at % every == 0 and at < len(values) - 2:
            parts.append(f'<text x="{x:.1f}" y="{height - 8}">{row["day"]}</text>')
    label = f"{len(values)} days, lowest {min(values):,.0f}, highest {max(values):,.0f} USD"
    return (
        f'<div class="box"><svg class="chart" viewBox="0 0 {width} {height}" role="group"'
        f' aria-label="{label}">{"".join(parts)}</svg></div>'
    )


def _column(x: float, thick: float, base: float, end: float) -> str:
    """Square at the zero line, rounded at the other end."""
    size = abs(end - base)
    curve = min(4.0, thick / 2, size)
    way = 1 if end > base else -1  # 1 = downwards
    turn = 0 if way == 1 else 1
    return (
        f"M{x:.1f} {base:.1f}V{end - way * curve:.1f}"
        f"a{curve:.1f} {curve:.1f} 0 0 {turn} {curve:.1f} {way * curve:.1f}"
        f"h{thick - 2 * curve:.1f}"
        f"a{curve:.1f} {curve:.1f} 0 0 {turn} {curve:.1f} {-way * curve:.1f}V{base:.1f}Z"
    )

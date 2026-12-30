"""Draws the month-end report: three pages. The commentary is left blank for a person to write."""

import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from market_desk.book_report import CAUSE_NAMES
from market_desk.month_end import Month
from market_desk.report import SAMPLE_WARNING

INK, SOFT, LINE = HexColor("#191919"), HexColor("#666666"), HexColor("#D8D8D4")
BLUE, AMBER = HexColor("#257DE0"), HexColor("#FBB315")
SIDE = 18 * mm
WIDTH = A4[0] - 2 * SIDE
SHOWN_BREAKS, SHOWN_DAYS = 14, 8
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")  # fmt: skip


def _style(name: str, size: float, **more) -> ParagraphStyle:
    more = {"fontName": "Helvetica", "textColor": INK, "leading": size * 1.35} | more
    return ParagraphStyle(name, fontSize=size, **more)


TITLE = _style("title", 18, fontName="Helvetica-Bold", spaceAfter=2)
HEAD = _style("head", 11.5, fontName="Helvetica-Bold", spaceBefore=10, spaceAfter=4)
TEXT, NOTE = _style("text", 9.5), _style("note", 8.5, textColor=SOFT, spaceAfter=4)
CELL = _style("cell", 8.5)


def write_pdf(path: Path, month: Month, source: str) -> None:
    """Three pages: results, differences and breaks, data quality."""
    warning = "PRIVATE. Made from licensed prices. Do not publish or share."
    if source == "sample":
        warning = SAMPLE_WARNING
    year, number = month.month.split("-")
    name = f"Month-end report, {MONTHS[int(number) - 1]} {year}"

    def frame(canvas, document) -> None:
        """The warning and the page number, on every page."""
        canvas.saveState()
        canvas.setStrokeColor(AMBER)
        canvas.setLineWidth(1.2)
        canvas.roundRect(SIDE, A4[1] - 19 * mm, WIDTH, 8 * mm, 2 * mm)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.drawString(21 * mm, A4[1] - 16.2 * mm, warning)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(SOFT)
        canvas.drawString(SIDE, 11 * mm, "Simulated portfolio, no real money. Built with an AI"
                          " assistant. Not investment advice.")  # fmt: skip
        canvas.drawRightString(A4[0] - SIDE, 11 * mm, f"Page {document.page}")
        canvas.restoreState()

    path.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(path), pagesize=A4, title=name, author="Market control desk", invariant=1,
        leftMargin=SIDE - 6, rightMargin=SIDE - 6,  # the frame adds 6 points
         topMargin=24 * mm, bottomMargin=18 * mm,
    )  # fmt: skip
    story = [
        Paragraph(name, TITLE),
        *_results(month),
        PageBreak(),
        *_differences(month),
        PageBreak(),
        *_quality(month),
    ]
    document.build(story, onFirstPage=frame, onLaterPages=frame)


# --- small pieces ---


def _usd(amount: float) -> str:
    return f"{round(amount):,}" if round(amount) else "0"


def _table(header: list[str], rows: list[list], widths: list[float], numbers: set[int],
           total: bool = False) -> Table:  # fmt: skip
    """widths are shares of the page. Text cells wrap; cells of the columns in numbers do not."""

    def cell(at: int, value: str):
        return value if at in numbers else Paragraph(value, CELL)

    body = [[cell(at, value) for at, value in enumerate(row)] for row in rows]
    table = Table([header, *body], colWidths=[WIDTH * w / sum(widths) for w in widths],
                  hAlign="LEFT", repeatRows=1)  # fmt: skip
    look = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), SOFT),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (0, -1), 0),
    ]
    look += [("ALIGN", (at, 0), (at, -1), "RIGHT") for at in numbers]
    if total:
        look.append(("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8.5))
    table.setStyle(TableStyle(look))
    return table


def _reason(text: str) -> str:
    """A link instead of a long address."""
    return re.sub(
        r"https://www\.sec\.gov/[\w/.-]+",
        lambda found: f'<link href="{found[0]}"><u>the filing</u></link>',
        escape(text),
    )


# --- page 1 ---


def _results(month: Month) -> list:
    count = "Official count" if month.kind == "official" else "Trial. Nothing here counts"
    first, last = month.days[0]["day"], month.days[-1]["day"]
    top = [
        ["Value at the start", _usd(month.opening)],
        ["Independent P&amp;L of the month", _usd(month.pnl)],
        [f"Value on {last}", _usd(month.closing)],
        ["P&amp;L reported by the desk", _usd(month.desk_pnl)],
        ["Desk less independent", _usd(month.difference)],
    ]
    causes = [
        [CAUSE_NAMES[name].capitalize(), _usd(amount)] for name, amount in month.causes.items()
    ]
    causes.append(["<b>Independent P&amp;L</b>", _usd(month.pnl)])
    best, worst = month.companies[:4], month.companies[-4:][::-1]
    pairs = [
        [a, _usd(x), b, _usd(y)] for (a, x), (b, y) in zip(best, worst, strict=True)
    ]  # fmt: skip
    lines = Table([[""]] * 5, colWidths=[WIDTH], rowHeights=[6.5 * mm] * 5)
    lines.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE)]))
    return [
        Paragraph(f"{count}. {len(month.days)} trading days, {first} to {last}. USD.", NOTE),
        _table(["", "USD"], top, [3, 1], {1}),
        Paragraph("Independent P&amp;L by day, USD thousand", HEAD),
        _chart(month.days),
        Paragraph("Causes", HEAD),
        _table(["Cause", "USD"], causes, [3, 1], {1}, total=True),
        Paragraph("Companies", HEAD),
        _table(["Largest gains", "USD", "Largest losses", "USD"], pairs, [2, 1, 2, 1], {1, 3}),
        KeepTogether([
            Paragraph("Commentary", HEAD),
            Paragraph("Left blank on purpose. The owner of the project writes it by hand.", NOTE),
            lines,
        ]),
    ]  # fmt: skip


def _chart(days: list[dict]) -> Drawing:
    """One column a day from the zero line, in USD thousand."""
    values = [float(row["control_usd"]) / 1000 for row in days]
    low, high = min(0.0, *values), max(0.0, *values)
    size = max(high - low, 0.001)
    step = next(s * 10**p for p in range(-3, 9) for s in (1, 2, 5) if size / (s * 10**p) <= 5)
    low, high = step * (low // step), step * -(-high // step)
    height, left, bottom, top = 128.0, 34.0, 16.0, 6.0
    scale = (height - bottom - top) / (high - low)
    slot = (WIDTH - left) / len(values)
    drawing = Drawing(WIDTH, height)

    def y(value: float) -> float:
        return bottom + (value - low) * scale

    for number in range(round((high - low) / step) + 1):
        tick = low + number * step
        drawing.add(Line(left, y(tick), WIDTH, y(tick), strokeColor=LINE, strokeWidth=0.5))
        drawing.add(String(left - 5, y(tick) - 3, f"{tick:,.0f}", fontName="Helvetica",
                           fontSize=7.5, fillColor=SOFT, textAnchor="end"))  # fmt: skip
    thick = min(slot - 3, 20)
    for at, (row, value) in enumerate(zip(days, values, strict=True)):
        x = left + at * slot + (slot - thick) / 2
        drawing.add(Rect(x, min(y(0), y(value)), thick, abs(value) * scale, fillColor=BLUE,
                         strokeColor=None))  # fmt: skip
        if at % 3 == 0:
            drawing.add(String(x + thick / 2, 3, row["day"][5:], fontName="Helvetica",
                               fontSize=7.5, fillColor=SOFT, textAnchor="middle"))  # fmt: skip
    drawing.add(Line(left, y(0), WIDTH, y(0), strokeColor=SOFT, strokeWidth=0.6))
    return drawing


# --- page 2 ---


def _differences(month: Month) -> list:
    reasons = [[escape(name), str(seen or ""), _usd(usd)] for name, seen, usd in month.reasons]
    reasons.append(["<b>Desk less independent</b>", "", _usd(month.difference)])
    rows = sorted(month.breaks, key=lambda row: -abs(float(row["largest_usd"])))
    table = []
    for row in rows[:SHOWN_BREAKS]:
        effect = month.open_at_end.get((row["name"], row["item"]))
        table.append(
            [escape(row["name"]), escape(row["item"]), row["first_seen"],
             "closed" if effect is None else "OPEN", _usd(float(row["largest_usd"])),
             "" if effect is None else _usd(effect)]
        )  # fmt: skip
    more = len(rows) - SHOWN_BREAKS
    score = [
        [timing, str(days), f"{planted:,.0f}", f"{found:,.0f}", f"{false:,.0f}", _usd(missed)]
        for timing, days, planted, found, false, missed in month.score
    ]
    return [
        Paragraph("Why the desk differed", HEAD),
        Paragraph("An error counts on the day it appears and counts back on the day it goes. So an"
                  " error that came and went inside the month adds nothing to the total.", NOTE),
        _table(["Reason", "Breaks", "USD"], reasons, [4, 1, 1], {1, 2}, total=True),
        Paragraph(f"Breaks seen in the month: {len(rows)}."
                  f" Open at the end: {len(month.open_at_end)}", HEAD),
        Paragraph("Largest is the largest effect up to the last run, which can be after the month."
                  + (f" {more} smaller breaks are in breaks.csv." if more > 0 else ""), NOTE),
        _table(["Break", "Item", "First seen", "At month end", "Largest, USD", "Open, USD"],
               table, [3.4, 1.6, 1.2, 1.2, 1.2, 1.1], {4, 5}),
        Paragraph("Score of the checks", HEAD),
        Paragraph("Of the whole count up to the last run, not of the month. The errors are planted"
                  " at random and the checks never see the key.", NOTE),
        _table(["Days done", "Days", "Planted", "Found", "False alarms", "Missed, USD"], score,
               [2, 1, 1, 1, 1.2, 1.2], {1, 2, 3, 4, 5}),
    ]  # fmt: skip


# --- page 3 ---


def _quality(month: Month) -> list:
    late = sum(row["timing"] == "caught up" for row in month.days)
    days = [["Trading days", str(len(month.days))]]
    days += [[f"Price checks {colour}", str(month.colours[colour])]
             for colour in ("green", "amber", "red")]  # fmt: skip
    days.append(["Days booked late (caught up)", str(late)])
    shown = [
        [day, colour, "; ".join(_reason(text) for text in reasons)]
        for day, colour, reasons in month.not_green[:SHOWN_DAYS]
    ]
    more = len(month.not_green) - SHOWN_DAYS
    problems = [_table(["Day", "Colour", "Reason"], shown, [1, 0.8, 6], set())] if shown else []
    if more > 0:
        problems.append(Paragraph(f"{more} more days are in the run's status page.", NOTE))
    sign = Table([["Prepared by", "", "Date", ""], ["Reviewed by", "", "Date", ""]],
                 colWidths=[24 * mm, 70 * mm, 14 * mm, 40 * mm], rowHeights=[10 * mm] * 2,
                 hAlign="LEFT")  # fmt: skip
    sign.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                              ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                              ("LEFTPADDING", (0, 0), (0, -1), 0),
                              ("LINEBELOW", (1, 0), (1, -1), 0.6, SOFT),
                              ("LINEBELOW", (3, 0), (3, -1), 0.6, SOFT)]))  # fmt: skip
    return [
        Paragraph("Data quality: prices", HEAD),
        _table(["", "Days"], days, [3, 1], {1}),
        Paragraph("Days that were not green", HEAD),
        *(problems or [Paragraph("None.", TEXT)]),
        Paragraph("Data quality: company reports", HEAD),
        Paragraph(f"{len(month.filed)} of the companies' newest reports were filed in the month."
                  f" Over all companies, {month.missing} figures are missing and shown as missing."
                  " The flags below are on the newest report of each company at the last run. A"
                  " flag asks for an explanation; it is not proof of an error.", NOTE),
        _table(["Check", "Companies"], [[escape(name), str(n)] for name, n in month.flags],
               [5, 1], {1}),
        Paragraph("Not covered", HEAD),
        Paragraph("The two records use the same price source, so an error in the source can pass"
                  " both. The limit of 0.2% on closes has not been tested against a second real"
                  " source. A split or spin-off that the source leaves out can be missed. There are"
                  " no real trades, taxes or financing costs.", TEXT),
        Spacer(1, 4 * mm),
        KeepTogether([Paragraph("Sign-off", HEAD), sign]),
    ]  # fmt: skip

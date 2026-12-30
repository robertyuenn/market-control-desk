"""Builds the valuation workbook of the five research companies. Every assumption is left blank.

Facts have a link each. Calculations are formulas. Yellow cells belong to the person who values the
companies: until they are filled in, the results stay blank. There is no rating and no view in it.
"""

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.properties import PageSetupProperties

from market_desk.affo import QUARTER_END, TOTALS, Item, check_totals
from market_desk.errors import DeskError

FONT = "Arial"
BLUE, GREEN, BLACK, GREY = "0000FF", "008000", "000000", "666666"
YELLOW = PatternFill("solid", fgColor="FFFF00")
HEAD = PatternFill("solid", fgColor="E8E8E4")
THIN = Border(bottom=Side(style="thin", color="CCCCCC"))
MONEY = '#,##0.0;(#,##0.0);"-"'
PERCENT = '0.0%;(0.0%);"-"'
TIMES = '0.0"x"'
USD = "0.00;(0.00)"
YEARS = 5
SCENARIOS = ("Low", "Middle", "High")

# (row label, number format, note). The first three differ by scenario, the others do not.
BY_SCENARIO = (
    ("Revenue growth a year", PERCENT, "Percent a year, the same for five years"),
    (
        "Interest rate on new debt",
        PERCENT,
        "Percent; replaces today's average rate as debt is renewed",
    ),
    ("AFFO multiple", TIMES, "Value of one share divided by next year's AFFO for one share"),
)
BY_COMPANY = (
    ("Share of extra revenue that becomes AFFO", PERCENT, "Percent"),
    ("Share of debt renewed each year", PERCENT, "Percent; the total stops at 100%"),
    ("Share of AFFO left for shareholders", PERCENT, "Percent, after spending on growth"),
    ("Return shareholders require", PERCENT, "Percent a year"),
    ("Growth after year five", PERCENT, "Percent a year; must be below the line above"),
)
PRICE = "Share price, if you want the multiple it implies"


def write_workbook(path: Path, affo: list[Item], inputs: list[Item], revenue: list[tuple]) -> None:
    """revenue holds (ticker, quarter end, USD, link) for the last four quarters of each company."""
    if path.exists() and _filled(path):
        raise DeskError(
            f"{path.name} has assumptions in it, so it is not replaced. Rename it first."
        )
    names = list(dict.fromkeys(item.ticker for item in affo))
    book = Workbook()
    _read_me(book.active)
    _sources(book.create_sheet("Sources"), affo, inputs, revenue)
    _bridge(book.create_sheet("AFFO"), names, affo)
    _facts(book.create_sheet("Facts"), names, inputs)
    _assumptions(book.create_sheet("Assumptions"), names)
    _valuation(book.create_sheet("Valuation"), names)
    for sheet in book:
        sheet.sheet_view.showGridLines = False
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToHeight = 0  # as many pages long as it needs, one page wide
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    book.calculation.fullCalcOnLoad = True
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def _filled(path: Path) -> bool:
    sheet = load_workbook(path)["Assumptions"]
    yellow = (c for row in sheet for c in row if c.fill.fgColor.rgb == "00FFFF00")
    return any(cell.value is not None for cell in yellow)


# --- small pieces ---


def _put(sheet, where: str, value, look: str | None = None, colour=BLACK, bold=False, fill=None):
    cell = sheet[where]
    cell.value = value
    cell.font = Font(name=FONT, size=10, color=colour, bold=bold)
    if look:
        cell.number_format = look
    if fill:
        cell.fill = fill
    return cell


def _title(sheet, words: str, note: str, widths: dict[str, float]) -> None:
    _put(sheet, "A1", words, bold=True).font = Font(name=FONT, size=14, bold=True)
    _put(sheet, "A2", note, colour=GREY)
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width


def _header(sheet, row: int, words: list[str], texts: str = "A") -> None:
    """texts names the columns that hold words, which start at the left."""
    for number, word in enumerate(words, 1):
        cell = _put(sheet, f"{get_column_letter(number)}{row}", word, bold=True, fill=HEAD)
        cell.alignment = Alignment(
            horizontal="left" if cell.column_letter in texts else "right", wrap_text=True
        )


# --- the sheets ---


def _read_me(sheet) -> None:
    sheet.title = "Read me"
    _title(sheet, "Valuation workbook: AMT, CCI, SBAC, EQIX, DLR", "", {"A": 110})
    lines = [
        "In it: facts with a link each, and formulas. Not in it: a view, a rating or a target.",
        "Every yellow cell on the sheet Assumptions is blank on purpose. Fill them in yourself, and"
        " write down the reason in the column beside them.",
        "Until all the cells of a company are filled, its results stay blank.",
        "",
        "Colours: blue = copied from a source. Black = a formula. Green = taken from another sheet."
        " Yellow = yours to fill in.",
        "",
        "Order of the sheets: Sources, AFFO, Facts, Assumptions, Valuation.",
        "",
        "How the value is worked out, twice:",
        "1. AFFO of next year for one share, times the multiple.",
        "2. A check: AFFO of five years left for shareholders, and what follows, at today's value.",
        "AFFO of a year = AFFO of 2026 + extra revenue x the share that becomes AFFO"
        " - debt renewed so far x (new rate - today's average rate).",
        "",
        "Weak points:",
        "- The five companies define AFFO in five ways. The sheet AFFO shows where they differ.",
        "- The AFFO figures were read once, by an AI assistant, on 30 December 2026. The lines add"
        " up to the printed totals. Nobody has read them a second time.",
        "- American Tower's own site refused the reader. Its release was read at nasdaq.com.",
        "- AFFO of 2026 is the middle of each company's own outlook. DLR gives no AFFO outlook, so"
        " its last four quarters are used, without the net promote fee of the second quarter.",
        "- DLR's revenue of the last four quarters still holds that promote fee.",
        "- Today's average rate is one quarter's interest times four, divided by debt. Interest put"
        " into buildings is included for DLR only, so EQIX's rate looks too low.",
        "- The number of shares stays the same. New shares and buybacks are left out.",
        "- The method and the three scenarios are proposed. The owner has not chosen them yet.",
        "",
        "Built with an AI assistant. Not investment advice.",
    ]
    for row, text in enumerate(lines, 3):
        _put(sheet, f"A{row}", text).alignment = Alignment(wrap_text=True, vertical="top")


def _sources(sheet, affo: list[Item], inputs: list[Item], revenue: list[tuple]) -> None:
    """One row for each figure. The other sheets add these rows up."""
    widths = {
        "A": 9,
        "B": 16,
        "C": 62,
        "D": 15,
        "E": 16,
        "F": 16,
        "G": 27,
        "H": 60,
        "I": 12,
        "J": 14,
    }
    _title(sheet, "Sources", f"One figure, one link. Quarter ended {QUARTER_END}.", widths)
    _header(sheet, 4, ["Ticker", "Part", "Line as printed", "Amount", "Unit", "USD million",
                       "Group (ours)", "Link", "Read on", "Second reader"], "ABCEGHIJ")  # fmt: skip
    rows = [
        (i.ticker, i.part, i.line, i.printed, i.unit, i.group, i.link, i.read_on, i.second_reader)
        for i in [*affo, *inputs]
    ]
    rows += [
        (ticker, "revenue", f"Revenue, quarter ended {end}", usd / 1e6, "USD million", "", link,
         "SEC data", "")
        for ticker, end, usd, link in revenue
    ]  # fmt: skip
    for row, (ticker, part, line, amount, unit, group, link, read, second) in enumerate(rows, 5):
        for column, value in zip(
            "ABCEGIJ", (ticker, part, line, unit, group, read, second), strict=True
        ):
            _put(sheet, f"{column}{row}", value or None)
        _put(sheet, f"D{row}", amount, "#,##0.0##", BLUE)
        if unit != "USD":
            divide = "/1000" if unit.startswith("thousand") or unit == "USD thousand" else ""
            _put(sheet, f"F{row}", f"=D{row}{divide}", "#,##0.000")
        _put(sheet, f"H{row}", link, colour=BLUE).hyperlink = link
    sheet.freeze_panes = "D5"


def _sum(ticker: str, part: str, group: str = "") -> str:
    """Add up rows of the sheet Sources, in millions."""
    more = f",Sources!$G:$G,{group}" if group else ""
    return f"SUMIFS(Sources!$F:$F,Sources!$A:$A,{ticker},Sources!$B:$B,{part}{more})"


def _bridge(sheet, names: list[str], affo: list[Item]) -> None:
    widths = {"A": 38} | {get_column_letter(n + 2): 13 for n in range(len(names))}
    _title(sheet, "From net income to AFFO, USD million",
           "Each company's own lines, put into our groups. The groups are proposed.",
           widths)  # fmt: skip
    _header(sheet, 4, ["Three months", *names])
    groups = list(dict.fromkeys(item.group for item in affo if item.group))
    labels = {"start": "Net income, as each company starts", "to_ffo": "To FFO: property costs"}
    row = 5
    for part, words in labels.items():
        _put(sheet, f"A{row}", words)
        for column in _columns(names):
            _put(sheet, f"{column}{row}", "=" + _sum(f"{column}$4", f'"{part}"'), MONEY, GREEN)
        row += 1
    for group in groups:
        _put(sheet, f"A{row}", group)
        for column in _columns(names):
            both = "+".join(
                _sum(f"{column}$4", f'"{p}"', f"$A{row}") for p in ("to_core", "to_affo")
            )
            _put(sheet, f"{column}{row}", "=" + both, MONEY, GREEN)
        row += 1
    total, printed, gap, allowed, verdict, shares, each, upkeep = range(row, row + 8)
    limit = {c.ticker: 0.0 for c in check_totals(affo)}
    for check in check_totals(affo):
        limit[check.ticker] += check.allowed / 1000
    for number, words in ((total, "AFFO, added up"), (printed, "AFFO, as printed"),
                          (gap, "Difference"),
                          (allowed, "Most that rounding can explain"), (verdict, "Check"),
                          (shares, "Diluted shares, million"), (each, "AFFO for one share, USD"),
                          (upkeep, "Upkeep spending, share of AFFO")):  # fmt: skip
        _put(sheet, f"A{number}", words, bold=number in (total, each))
    cap_row = 5 + len(labels) + groups.index("upkeep capital spending")
    for name, column in zip(names, _columns(names), strict=True):
        cell = _put(
            sheet, f"{column}{total}", f"=SUM({column}5:{column}{total - 1})", MONEY, bold=True
        )
        cell.border = THIN
        _put(sheet, f"{column}{printed}", "=" + _sum(f"{column}$4", '"affo"'), MONEY, GREEN)
        _put(sheet, f"{column}{gap}", f"={column}{total}-{column}{printed}", "0.000")
        _put(sheet, f"{column}{allowed}", limit[name], "0.000")
        test = f'=IF(ABS({column}{gap})<={column}{allowed}+0.000001,"fits","DOES NOT FIT")'
        _put(sheet, f"{column}{verdict}", test).alignment = Alignment(horizontal="right")
        _put(sheet, f"{column}{shares}", "=" + _sum(f"{column}$4", '"shares"'), "#,##0.0", GREEN)
        _put(sheet, f"{column}{each}", f"={column}{printed}/{column}{shares}", USD, bold=True)
        _put(sheet, f"{column}{upkeep}", f"=-{column}{cap_row}/{column}{printed}", PERCENT)
    sheet.freeze_panes = "B5"


def _columns(names: list[str]) -> list[str]:
    return [get_column_letter(number + 2) for number in range(len(names))]


FACTS = ("AFFO of 2026", "Revenue, last four quarters", "Debt", "Interest, one quarter times four",
         "Today's average interest rate", "Diluted shares, million",
         "AFFO of 2026 for one share, USD")  # fmt: skip


def _facts(sheet, names: list[str], inputs: list[Item]) -> None:
    widths = {"A": 38} | {get_column_letter(n + 2): 13 for n in range(len(names))} | {"G": 70}
    _title(
        sheet,
        "Facts used in the valuation, USD million",
        "All taken from the sheet Sources.",
        widths,
    )
    _header(sheet, 4, ["", *names])
    outlook = {item.ticker for item in inputs if item.part == "affo_year_low"}
    for row, words in enumerate(FACTS, 5):
        _put(sheet, f"A{row}", words)
    for name, column in zip(names, _columns(names), strict=True):
        who = f"{column}$4"
        base = (
            f"=({_sum(who, '"affo_year_low"')}+{_sum(who, '"affo_year_high"')})/2"
            if name in outlook
            else "=" + _sum(who, '"affo_quarter"')
        )
        _put(sheet, f"{column}5", base, MONEY, GREEN)
        _put(sheet, f"{column}6", "=" + _sum(who, '"revenue"'), MONEY, GREEN)
        _put(sheet, f"{column}7", "=" + _sum(who, '"debt"'), MONEY, GREEN)
        _put(sheet, f"{column}8", f"=4*{_sum(who, '"interest"')}", MONEY, GREEN)
        _put(sheet, f"{column}9", f"={column}8/{column}7", PERCENT)
        _put(sheet, f"{column}10", "=" + _sum(who, '"shares"'), "#,##0.0", GREEN)
        _put(sheet, f"{column}11", f"={column}5/{column}10", USD)
    notes = {5: "Middle of the company's outlook. DLR: last four quarters less net promote",
             6: "DLR includes a promote fee of about 201 in the second quarter",
             8: "DLR includes interest put into buildings; the others do not",
             10: "Average of the third quarter"}  # fmt: skip
    for row, words in notes.items():
        _put(sheet, f"G{row}", words, colour=GREY)


def _block(number: int) -> int:
    """First row of a company's block on the sheet Assumptions."""
    return 5 + number * (len(BY_SCENARIO) + len(BY_COMPANY) + 4)


def _assumptions(sheet, names: list[str]) -> None:
    _title(sheet, "Assumptions: yours to fill in",
           "Yellow = blank on purpose. Type percentages with the % sign.",
           {"A": 46, "B": 12, "C": 12, "D": 12, "E": 62, "F": 50})  # fmt: skip
    share = DataValidation(type="decimal", operator="between", formula1="-1", formula2="1",
                           allow_blank=True, showErrorMessage=True, errorTitle="Percent",
                           error="Type a percentage with the % sign, up to 100%.")  # fmt: skip
    above = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True,
                           showErrorMessage=True, errorTitle="Number",
                           error="Type a number above zero.")  # fmt: skip
    sheet.add_data_validation(share)
    sheet.add_data_validation(above)
    for number, name in enumerate(names):
        top = _block(number)
        _header(sheet, top, [name, *SCENARIOS, "What to type", "Your reason and source"], "AEF")
        row = top + 1
        for words, look, note in BY_SCENARIO:
            _label(sheet, row, words, note)
            for column in "BCD":
                (share if look == PERCENT else above).add(
                    _put(sheet, f"{column}{row}", None, look, BLUE, fill=YELLOW)
                )
            row += 1
        for words, look, note in (
            *BY_COMPANY,
            (PRICE, USD, "USD. Optional. Keep real prices private"),
        ):
            _label(sheet, row, words, note)
            (share if look == PERCENT else above).add(
                _put(sheet, f"B{row}", None, look, BLUE, fill=YELLOW)
            )
            row += 1
    sheet.freeze_panes = "B4"


def _label(sheet, row: int, words: str, note: str) -> None:
    _put(sheet, f"A{row}", words)
    _put(sheet, f"E{row}", note, colour=GREY)
    _put(sheet, f"F{row}", None, fill=YELLOW)


def _valuation(sheet, names: list[str]) -> None:
    widths = {"A": 44} | dict.fromkeys("BCDEFG", 13)
    _title(sheet, "Valuation: worked out from your assumptions",
           "Blank until every yellow cell of the company is filled, apart from the price. USD for"
           " one share, unless it says million.", widths)  # fmt: skip
    row = 4
    for number, name in enumerate(names):
        fact, top = _columns(names)[number], _block(number)
        first, common = top + 1, top + 1 + len(BY_SCENARIO)
        extra, renewed, left, need, late = (f"Assumptions!$B${common + n}" for n in range(5))
        price = f"Assumptions!$B${common + 5}"
        base, revenue, debt, rate, shares = (f"Facts!${fact}${r}" for r in (5, 6, 7, 9, 10))
        ready = (f"COUNT(Assumptions!$B${first}:$D${first + 2})+"
                 f"COUNT(Assumptions!$B${common}:$B${common + 4})=14,{need}>{late}")  # fmt: skip
        _header(sheet, row, [name, *SCENARIOS])
        labels = [f"AFFO, year {year}, USD million" for year in range(1, YEARS + 1)]
        labels += ["AFFO of next year for one share", "1. Value from the multiple",
                   "2. Value from five years and after", "Second less first",
                   "Multiple of 2026 AFFO that the price implies"]  # fmt: skip
        for step, words in enumerate(labels, 1):
            _put(sheet, f"A{row + step}", words, bold=words[0] in "12")
        for column in "BCD":
            growth, new_rate, times = (f"Assumptions!{column}${first + n}" for n in range(3))

            def when(formula: str, ready=ready) -> str:
                return f'=IF(AND({ready}),{formula},"")'

            for year in range(1, YEARS + 1):
                amount = (f"{base}+{extra}*{revenue}*((1+{growth})^{year}-1)"
                          f"-{debt}*MIN(1,{renewed}*{year})*({new_rate}-{rate})")  # fmt: skip
                _put(sheet, f"{column}{row + year}", when(amount), MONEY)
            one = row + YEARS + 1
            _put(sheet, f"{column}{one}", when(f"{column}{row + 1}/{shares}"), USD)
            _put(sheet, f"{column}{one + 1}", when(f"{column}{one}*{times}"), USD, bold=True)
            years = "+".join(
                f"{column}{row + year}/(1+{need})^{year}" for year in range(1, YEARS + 1)
            )
            after = f"{column}{row + YEARS}*(1+{late})/({need}-{late})/(1+{need})^{YEARS}"
            both = f"{left}*({years}+{after})/{shares}"
            _put(sheet, f"{column}{one + 2}", when(both), USD, bold=True)
            _put(sheet, f"{column}{one + 3}", when(f"{column}{one + 2}-{column}{one + 1}"), USD)
        implied = f'=IF(COUNT({price})=1,{price}/Facts!{fact}$11,"")'
        _put(sheet, f"B{row + len(labels)}", implied, TIMES)
        row += len(labels) + 2
    sheet.freeze_panes = "B4"


def printed_totals(affo: list[Item]) -> dict[tuple[str, str], Item]:
    """The totals as the companies print them, by ticker and kind."""
    kinds = (*TOTALS, "per_share")
    return {(item.ticker, item.part): item for item in affo if item.part in kinds}

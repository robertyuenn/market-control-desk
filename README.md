# Market control desk

A daily run that collects closing prices and SEC figures for 105 large US-listed companies we
chose, checks them, and says plainly when something is missing, late or odd.

![The local web page after a demo run: status, alerts, the simulated portfolio and its P&L by day. All prices are invented](docs/sample-page.png)

**Read this first**

- **The portfolio is simulated.** No real money. Its amounts and trades are invented.
- **The three stages are built, but nothing official has started.** The official count of planted
  errors opens on 11 January 2027. Until then the book is a trial that does not count.
- **The valuation has no view in it.** Its assumptions are blank until the owner fills them in.
- **The prices in the demo are invented** and marked SAMPLE. The figures from SEC filings are real.
- **It was built with an AI assistant**, which wrote most of the code and documents. The daily
  numbers themselves use no AI: every figure comes from a filing or from arithmetic you can read.
- **It is not investment advice.** It gives no ratings, target prices or recommendations.
- The company list is our own choice. It is not an index and does not follow one.

## Try it

You need an internet connection, but no key and no account. Tested with Python 3.14.5 on macOS
only.

```bash
./demo.sh
```

The first run takes a minute or two, because it reads 105 companies from `data.sec.gov`. Run it
again on the same day and nothing changes. `./demo.sh --no-sec` leaves the SEC part out.

After that, two more programs can run. Both use what the daily run wrote:

```bash
.venv/bin/python run_month_end.py --source sample
```

```bash
.venv/bin/python run_valuation.py
```

The first writes a three-page PDF of the last full month: P&L and causes, breaks and score, and data
quality. The commentary and the sign-off are blank for a person. The second writes an Excel workbook
of the five research companies. Its yellow cells are blank, so its results are blank too.

## What one run does

1. Works out which US trading days are finished, with holidays and early closes.
2. Fetches closes, splits and dividends for every day not done yet. Missed days are caught up and
   marked "caught up", apart from days done on schedule.
3. Looks again at the last five sessions. A changed price is kept as a correction next to the old
   one. The database refuses to change or delete a row.
4. Asks the SEC for new filings and loads the numbers of companies that have a new report. An 8-K of
   a held company that may mean a split or spin-off turns that day amber.
5. Checks the statements.
6. Books the day for the simulated portfolio twice, in an independent record and in a front-office
   record with planted errors. Compares the two and lists every difference as a break.
7. Writes its results in `output/`.

Each day is green, amber (look at it) or red (failed; it is tried again next time). If a run fails,
`status.txt` starts with `STATUS: RED` and the exit code is 1. The second line counts the open breaks:
a run can be green while the two records still differ.

On real prices the screen shows counts and percentages only. The amounts are in the files.

| File | What it holds |
|---|---|
| `status.txt` | One page: is anything wrong today? |
| `figures.csv` | Each figure with its SEC tag, filing number, filing date and link |
| `checks.csv` | Every check that raised a flag or could not be done, with the reason |
| `coverage.csv` | One line per company: found, worked out, missing, flagged |
| `desk.html` | The same results as one page. Open it in a browser; it loads nothing from the internet |
| `daily_pnl.csv` | Each day's P&L on both sides, and its causes |
| `positions.csv` | Shares and closes on both sides on the last day |
| `breaks.csv` | Every difference found, its age and its size in USD |
| `differences.csv` | Each day's difference between the two records, step by step, adding up to the total |
| `scorecard.csv` | Planted errors found and missed, days on schedule and caught up apart |

[docs/coverage.csv](docs/coverage.csv) is a copy from 30 December 2026.

## How the SEC figures are picked

- Rules in [concepts.toml](config/concepts.toml) list the tags for each figure in order. A tag that
  is known to hold only part of a figure is not used.
- A 10-Q cash flow covers the year to date, so quarters are worked out by subtraction. The fourth
  quarter is the year less nine months. If the basis changed in between, the quarter stays missing.
- When no rule fits, the answer is "missing" with a reason. It is never a guess.

## How the portfolio is controlled

Two records are kept of the same 25 shares. The **independent record** uses the provider's closes. The
**front office's record** starts as a copy, with small honest price differences. Then errors are
planted at random: a trade left out or booked twice, a wrong quantity or price, a stale or wrong
close, a wrong dividend, a missed split, an amount typed into the P&L. After some days the desk puts
the error right.

Daily P&L = price moves + new trades + dividends - fees + corrections of earlier days. Opening value
plus P&L must equal closing value on both sides, or the run stops.

Ten checks compare the records. They never see what was planted: the answer key is a separate file,
used only to keep the score. On 300 invented markets the checks found 87% to 100% of the errors,
depending on the check. **These numbers are high because one author wrote the data, the errors and
the checks.** They show that the parts fit together, not how the checks would do on a real desk. See
[detection-results.md](docs/detection-results.md).

## AFFO of the five research companies

AFFO is not in the SEC's structured data. So 98 rows were copied from the companies' releases for the
third quarter of 2026 into [affo_2026q3.csv](config/affo_2026q3.csv), each with its link.

- The lines add up to every printed total. Crown Castle's rounded lines miss by USD 1 million, which
  rounding allows. AFFO divided by the shares gives every printed amount per share.
- **They were read by AI tools, not by a person.** A second AI tool read 42 of the amounts on its own, and
  all 42 agreed. The column for a second reader is empty until a person has read them.
- American Tower's own site refused the reader, so its release was read at nasdaq.com.
- The five definitions differ, so the amounts should not be compared without the lines behind them.

The desk also flagged Crown Castle's low operating cash flow. The reason is in
[cci-q3-2026-cash-flow.md](docs/cci-q3-2026-cash-flow.md).

## What was checked

- 51 numbers from 15 companies were read from company documents and compared: all agree. 33 of them
  come from the filings of 8 companies. The other 18 come from company releases, 8 of those only
  from search extracts, which is weaker. See [hand-check.csv](docs/hand-check.csv) and
  `run_hand_check.py`.
- Every P&L line of the demo's independent record was worked out again by a separate script that shares
  no code with the project: 1,525 lines, no difference.
- The workbook was filled in with test values and compared with a separate calculation: no difference.
  It has 406 formulas and no error.
- The month-end report stops if the month does not add up in four ways.
- The tests need no network: `.venv/bin/python -m pytest` and `.venv/bin/ruff check .`

## Limits

- **Real prices have run only as a trial.** The first load, in December 2026, covered 497 trading days,
  all but one of them caught up afterwards. The official count has not started. Results made from real
  prices stay out of this repository.
- **Only one real price source is held.** The second close is that same price with small invented
  differences. **So the 0.2% limit for closes is proposed and not validated against a second real source**, and
  the false alarms counted say nothing about how often two real sources differ.
- **Massive's close is not always the official closing price.** It says so itself.
- The portfolio has shares only: no options, currencies, interest, tax or settlement dates. The
  provider has no spin-offs, so they come from a list kept by hand, `config/events.csv`. One that is
  not on the list stops the day only if the provider calls it an odd split. If the provider lists
  nothing, it shows as a loss. If it came with a reverse split, it can even look like a normal day.
- **An alert for missed splits and spin-offs catches some, not all.** The day turns amber when a held
  company files an 8-K with item 2.01 or 3.03. In 2025 and 2026 that gave 4 alerts for nothing on 25
  shares. It would have caught Honeywell's event of June 2026, which the provider left out. It would
  not have caught Honeywell's spin-off of October 2025, which came with item 8.01 only; that one was
  stopped by its odd split ratio. An event with neither sign still passes unseen.
- **Operating income is the weakest figure.** Companies use its tag for different things. Honeywell
  put segment profit there, so the figure is left out for that company. Others may differ too.
- A flag is a question, not proof of an error. A pass means the tagged numbers agree with each
  other, not that the company is right.
- Some checks cannot be done for some companies, for example when total liabilities are not tagged.
  They are listed as "not testable".
- Market closures that no rule predicts, such as a day of mourning, must be added by hand.
- Not covered: banks, insurers, foreign filers, intraday prices, notes and segment tables.

## Data rights

- SEC figures are shown with links to their filings. The SEC did not make or check this project.
- Provider prices, and anything from which they could be read back, stay in `data/` and `output/`,
  which git ignores. [DECISIONS.md](DECISIONS.md) says what each provider allows.

## Where things are

| Path | What it does |
|---|---|
| `run_daily.py` | One run, start to finish |
| `src/market_desk/sessions.py` | Trading days, holidays, early closes |
| `src/market_desk/prices.py` | Price sources: sample and Massive |
| `src/market_desk/daily.py` | Which days to do, and their colour |
| `src/market_desk/store.py` | The append-only database |
| `src/market_desk/sec_client.py`, `sec_load.py` | Reading the SEC politely, and only what changed |
| `src/market_desk/figures.py` | Choosing tags and working out quarters |
| `src/market_desk/statement_checks.py` | The twelve checks on company reports |
| `src/market_desk/portfolio.py` | The portfolio, day by day, and the count it belongs to |
| `src/market_desk/book.py` | Bookings, positions and P&L |
| `src/market_desk/planting.py`, `score.py` | Planted errors and their key; the score |
| `src/market_desk/breaks.py` | The ten checks that compare the two records |
| `src/market_desk/report.py`, `book_report.py` | The status page and tables |
| `src/market_desk/page.py`, `page.css`, `page.js` | The local web page |
| `run_compare_closes.py` | Optional. Compares official closes, if somebody types some in, with the provider's |
| `src/market_desk/reconcile.py` | Explains the difference of one day, line by line |
| `src/market_desk/affo.py`, `workbook.py`, `run_valuation.py` | AFFO lines and the valuation workbook |
| `src/market_desk/month_end.py`, `month_pdf.py`, `run_month_end.py` | The month-end report |
| `run_measure.py` | Measures the ten checks on many invented markets |
| `config/` | Companies, tags, limits, portfolio and rules |
| `docs/schedule.md` | The daily job on the owner's computer, and how to install one. Nothing is installed for you |

## Licence

[MIT](LICENSE), for the code and documents written here. It gives no rights in SEC filings, company
releases or provider prices.

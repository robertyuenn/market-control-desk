# Market control desk

A daily run that collects closing prices and SEC figures for 105 large US-listed companies we
chose, checks them, and says plainly when something is missing, late or odd.

**Read this first**

- **This is stage 1 of 3.** It collects and checks data. The simulated portfolio, its P&L and the
  company research do not exist yet. When they come, no real money will be involved.
- **The prices in the demo are invented** and marked SAMPLE. The figures from SEC filings are real.
- **It was built with an AI assistant**, which wrote most of the code and documents. The daily
  numbers themselves use no AI: every figure comes from a filing or from arithmetic you can read.
- **It is not investment advice.** It gives no ratings, target prices or recommendations.
- The company list is our own choice. It is not an index and does not follow one.

## Try it

You need Python 3.14 and an internet connection. No key and no account.

```bash
./demo.sh
```

The first run takes a minute or two, because it reads 105 companies from `data.sec.gov`. Run it
again and nothing changes. `./demo.sh --no-sec` leaves the SEC part out.

## What one run does

1. Works out which US trading days are finished, with holidays and early closes.
2. Fetches closes, splits and dividends for every day not done yet. Missed days are caught up and
   marked "caught up", apart from days done on schedule.
3. Looks again at the last five sessions. A changed price is kept as a correction next to the old
   one. The database refuses to change or delete a row.
4. Asks the SEC for new filings and loads the numbers of companies that have a new report.
5. Checks the statements and writes four files in `output/`.

Each day is green, amber (look at it) or red (failed; it is tried again next time). If a run fails,
`status.txt` starts with `STATUS: RED` and the exit code is 1.

| File | What it holds |
|---|---|
| `status.txt` | One page: is anything wrong today? |
| `figures.csv` | Each figure with its SEC tag, filing number, filing date and link |
| `checks.csv` | Every check that raised a flag or could not be done, with the reason |
| `coverage.csv` | One line per company: found, worked out, missing, flagged |

[docs/coverage.csv](docs/coverage.csv) is a copy from 30 December 2026.

## How the SEC figures are picked

- Rules in [concepts.toml](config/concepts.toml) list the tags for each figure in order. A tag that
  is known to hold only part of a figure is not used.
- A 10-Q cash flow covers the year to date, so quarters are worked out by subtraction. The fourth
  quarter is the year less nine months. If the basis changed in between, the quarter stays missing.
- When no rule fits, the answer is "missing" with a reason. It is never a guess.

## What was checked

- 51 numbers from 15 companies were read from company documents and compared: all agree. 33 of them
  come from the filings of 8 companies. The other 18 come from company releases, 8 of those only
  from search extracts, which is weaker. See [hand-check.csv](docs/hand-check.csv) and
  `run_hand_check.py`.
- The tests need no network: `.venv/bin/python -m pytest` and `.venv/bin/ruff check .`

## Limits

- **Real prices have never been loaded.** The Alpaca reader was written from its documentation and
  tested on made-up replies only.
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
| `src/market_desk/prices.py` | Price sources: sample and Alpaca |
| `src/market_desk/daily.py` | Which days to do, and their colour |
| `src/market_desk/store.py` | The append-only database |
| `src/market_desk/sec_client.py`, `sec_load.py` | Reading the SEC politely, and only what changed |
| `src/market_desk/figures.py` | Choosing tags and working out quarters |
| `src/market_desk/statement_checks.py` | The eleven checks |
| `src/market_desk/report.py` | The status page and tables |
| `config/` | Companies, tags and limits |
| `docs/schedule.md` | How to run it every day. Nothing is installed for you |

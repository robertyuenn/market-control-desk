# Decisions

**Every choice marked "proposed" is NOT yet confirmed by the project owner.** Only the owner can
confirm it.

## Price provider: Massive, free plan "Stocks Basic"

**Chosen on review on 30 December 2026, in place of Alpaca. The owner opens the account.** The terms
below were read on that day on the provider's own pages. This is a plain reading, not legal advice.

| Question | What Massive says |
|---|---|
| Who may use it? | Adults who are not in a country under a US embargo ([terms](https://massive.com/legal/individuals-terms-of-service), 3.2, updated 24 Nov 2026). Where you live is not part of the test, but you must be "non-professional" ([checklist](https://massive.com/knowledge-base/article/am-i-a-professional-or-non-professional-subscriber)). **A job that needs a licence can change this, and Massive must be told** |
| May the data be stored? | Yes, for personal, non-commercial use: "access, download, store and use" ([data terms](https://massive.com/legal/market-data-terms-of-service), section 1, updated 3 Nov 2026) |
| When must it be deleted? | Within 30 days after the licence ends, for example when the account is closed. Automatic backups: 90 days (section 8) |
| What does it cost and give? | Free: 5 calls a minute, 2 years of history, end-of-day data, splits and dividends ([plans](https://massive.com/stocks)) |
| How are the closes fetched? | One call gives every US share for one day, not adjusted for splits ([page](https://massive.com/docs/rest/stocks/aggregates/daily-market-summary)). The first load is about 500 calls, so about 1 hour 45 minutes, once |
| When is a day ready? | From 20:15 New York time. Seen once: refused at 20:14 and open at 20:15 on 29 December 2026. Earlier, the answer is HTTP 403 ([help page](https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data)). The desk asks from 20:30 |
| Is it the official close? | **Not always.** It "usually matches" but is calculated separately, and the official one is not on the free plan ([help page](https://massive.com/knowledge-base/article/how-do-i-get-the-official-closing-price-for-a-stock)) |
| May it go to an AI tool? | Only a tool that works for you alone and does not learn from the data (section 5g). **Rule here: no real prices in an AI chat** |
| May it price something? | Not an index, a benchmark, a reference price or a financial product (section 5d). A private practice portfolio is none of these, in our reading |

Two years of history are counted from the moment of each call, so the oldest day moves every day. The
desk fixes its first day at the first run.

### Providers not chosen

| Provider, free plan | Why not |
|---|---|
| Alpaca Basic | Its website [terms](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf) say US residents only, its [paper trading page](https://docs.alpaca.markets/docs/paper-trading) says otherwise, and no clause plainly allows storage |
| Twelve Data Basic | No splits or dividends ([pricing](https://twelvedata.com/pricing)). Read by an AI helper, not a second time |
| Tiingo Starter | Its [terms](https://www.tiingo.com/tos), 1.6(a), forbid any lasting storage |
| Alpha Vantage | 25 requests a day ([support](https://www.alphavantage.co/support/)) |

### Showing results in public

**Rule: nothing calculated from a provider's prices is made public.** A public demo uses sample
prices only. Returns count as prices: with one known price, they give all others.

| Provider | What its terms say about results made from the data |
|---|---|
| Massive | A published chart or table built from the data is redistribution and needs a commercial licence ([help page](https://massive.com/knowledge-base/article/how-can-i-redistribute-massives-market-data)). Results that cannot be turned back into prices may be kept for **personal** use (section 5c). Other derived values are "a conversation", not a rule. Its NYSE agreement also counts everything that derives from NYSE data. **Not allowed without a written answer** |
| Alpaca | Data from which prices can be worked out counts as market data. Other results are not clearly covered. **Unclear, so not allowed** |
| Twelve Data | Outside display needs a plan or add-on that allows it (2.2b, 2.2e). **Unclear, so not allowed** |
| Tiingo | Starter results may exist only in memory (1.6a). **Not allowed** |
| Alpha Vantage | Personal and private use. No clause was found that allows public display. **Unclear, so not allowed** |

## SEC data

| Choice | Reason | Status |
|---|---|---|
| Only `data.sec.gov` is read, with the User-Agent `research-script/0.1`, at most 4 requests a second | It answers that name. `www.sec.gov` refused it (HTTP 403), so the program never asks there. Links to filings are for a person to open | Applied |
| SEC figures may be shown with links to their filings | The SEC's [website policy](https://www.sec.gov/about/privacy-information) says its content is public information that may be copied, and asks to be cited. It was read only as a search extract that may be old. **Open the page once before publishing** | Proposed |
| Files are kept in `data/sec/` and read again only when a new report appears | Fewer downloads | Applied |

## Companies

| Choice | Reason | Status |
|---|---|---|
| 105 companies in [companies.csv](config/companies.csv): 85 on Nasdaq, 20 on the NYSE | Large, varied, no banks or insurers, whose statements work differently. Say "large US-listed companies we chose"; this is not an index | Proposed |
| Digital Realty and Constellation also use a partner's file | They file one report together with a subsidiary, and the SEC lists some numbers under it. Only reports in the company's own filing list are accepted | Applied |
| SanDisk prices start on 2025-02-24 | It was not listed before. **The date is from memory and has not been checked** | Proposed |

## How figures are picked

| Choice | Reason | Status |
|---|---|---|
| Tags are tried in a fixed order. A lower tag is not used if it differed from a higher one by more than 0.5% within two years | It is probably only part of the figure. For the tower companies, one common tag holds a small part of revenue | Proposed |
| Quarters are taken as printed; otherwise year to date less the earlier year to date | 10-Q cash flows cover the year to date. The fourth quarter is the year less nine months | Proposed |
| A quarter stays missing if the tag or the basis changed inside the year | After a sale or spin-off, the two amounts cover different businesses. 17 quarters are missing for this reason | Proposed |
| Total liabilities not tagged: worked out as total less equity, and marked "worked out" | 28 companies in their newest reports. Such a figure is never used to test the balance it came from | Proposed |
| Honeywell has no operating income | The tag held segment profit: 8,699m in 2024, against 7,441m printed as operating income | Applied |
| Digital Realty's capex uses its tag for improvements to data centres | It has no ordinary capex tag. It may not match another company's capex | Proposed |

## Limits

Values are in [settings.toml](config/settings.toml). All are proposed.

| Setting | Proposed | Reason |
|---|---|---|
| First price day | 2024-12-31 on sample prices | On real prices, as far back as the plan reaches |
| Ask for a day from | 20:30 New York time | Massive opens the day to the free plan at 20:15 |
| Look back for splits and dividends | 45 days | Some are reported late |
| Look again at past prices | 5 sessions | Finds corrected closes. An older correction is not noticed |
| Unusual price move | 20% in a day, after splits | A person should look |
| First report loaded / checked | 2018 / 2023 | Older reports are not used later |
| Rounding | 3 of the smallest unit in the report | Printed sums are rounded |
| Unusual change in a figure | 50% from a year earlier | Gives 28 flags on the newest reports of 105 companies |
| Operating cash flow of one quarter, five research companies | 50% from a year earlier | Something to explain, not an error. Year to date can hide it: Crown Castle had 56m in the third quarter of 2026 against 714m |
| Late report | 45 days for a quarter, 65 for a year | The SEC's 40 and 60 days, plus 5 |

## Daily run

| Choice | Reason | Status |
|---|---|---|
| The database is append-only, and a changed value becomes a new version | History is never changed silently | Applied |
| A day is "on schedule" only if done before the next market open | Later stages count on-time and late days apart | Proposed |
| Red days are tried again on every run | A failure should not become a silent gap | Applied |
| Nothing starts by itself in a fresh copy | Only the owner may allow a schedule. See [schedule.md](docs/schedule.md) | Applied |
| One daily job on the owner's computer, from a separate live copy at a fixed commit | Work in the development folder cannot change or break the count | **Approved** on 30 December 2026 |

## Portfolio (stage 2)

The list of 25 shares and their amounts is in [portfolio.toml](config/portfolio.toml). **The owner
approved the shares, the amounts and Monday 11 January 2027 as the first official day on 30 December
2026.** The error rules and limits were not part of that approval and stay proposed.

| Choice | Reason | Status |
|---|---|---|
| USD 5,000,000 of invented capital, 25 shares, about 6% in cash | Round numbers, no real money | **Approved** |
| A few invented trades a day, up to 10% of a line | Without trades there is nothing to compare except prices | Proposed |
| Dividends count on the ex-date | The price falls on that day. Cash really arrives weeks later; the gap is not shown | Proposed |
| A price corrected later goes into the next day's P&L, under "corrections of earlier days" | A day that is closed is never reopened | Proposed |
| Spin-offs are taken from [events.csv](config/events.csv), a list checked by a person, and booked like a dividend: the new shares count as sold at their first close | Massive has no spin-offs. It listed two as splits of 1.061 and 1.323, and left out a third that came with a reverse split | Proposed |
| An event added to that list later also corrects days already loaded | The first load had stored a false split before the list existed | Applied |
| An 8-K of a held company with item 2.01 or 3.03 turns the day amber, on the evening of its filing day, unless a split or spin-off is held within 10 days | Measured on the 25 shares for 2025 and 2026: 5 filings, of which one was the Honeywell event the provider left out. Adding item 5.03 gives 20 filings and catches no more: a plain split shows as a large price move anyway. Item 8.01 is far too common | Proposed |
| A split with an odd ratio is refused and turns the day red | It is probably a spin-off, and would invent shares | Applied |
| No interest on cash, no tax on dividends, no borrowing cost | Kept simple; stated as a limit | Proposed |

## Planted errors and the count (stage 2)

| Choice | Reason | Status |
|---|---|---|
| Everything that decides what is planted and reported is in [rules.toml](config/rules.toml) and four code files. Their fingerprint is the name of the count, so **any change starts a new count by itself** | Nobody can improve the rules quietly after seeing results | Proposed |
| A real count never opens on a past day | Otherwise a good stretch could be chosen afterwards | Proposed |
| Before the official day the book runs on real prices as a trial, from the first price held. It has a name of its own, opens with its own purchases, and never counts | Problems with real data must show before the count, not during it | Asked for by the owner |
| The scorecard has four groups: trial or official, on schedule or caught up | They are never added together | Applied |
| On real prices the errors come from a random seed that is made on the computer and shown to nobody | The author of the checks cannot know them | Proposed |
| The answer key is a file of its own. The checks do not open it; a test makes sure | The checks must find errors by comparing records | Applied |
| The score leaves out errors that are still running | It must not tell the reader what to look for | Proposed |
| Days on schedule and days caught up later are scored apart | They are not the same achievement | Applied |
| One error per share at a time | Keeps cause and effect clear. Real life is messier | Proposed |
| Missed amounts are in USD | The book is in USD, and there is no source for exchange rates | Proposed |

| Limit | Proposed | Reason |
|---|---|---|
| Trade price | 1 cent | Both sides see the same confirmation |
| Close | 0.2% | Twice the usual honest difference in the invented data. **Not validated against a second real source.** Only one is held. Comparing with closes copied by hand is optional, and nothing waits for it |
| Stale close | unchanged and more than 0.1% off | An unchanged price while the market moved is extra evidence |
| Reported P&L without support | USD 1 | Rounding only |

Limits were tried on 100 invented markets and measured on 300 others:
[detection-results.md](docs/detection-results.md).

### Options in the portfolio: proposed no

They would need a model price and a volatility that the free plan does not give, so the numbers would
be invented on both sides. The sister project already covers options.

## Local web page (stage 3)

| Choice | Reason | Status |
|---|---|---|
| One file, written by the daily run and opened from the disk. No server, no libraries, nothing loaded from the internet | Fewest parts that can break or leak | Proposed |
| Its numbers are read back from the CSV files | The page and the tables cannot differ | Applied |
| With real prices it says PRIVATE at the top; with sample prices, SAMPLE | The price licence does not allow charts made from the data to be published | Applied |
| The state of the run and the open breaks are two lines | A run can be green while there is work left to do | Applied |
| The difference of the day is explained line by line: new, moving and closed breaks, small closes, rounding | A break that closes gives its effect back, so the total cannot be read from the open breaks | Applied |
| On real prices the screen shows counts and percentages only | An AI assistant may read the screen. Two amounts per share and one day's results were once shown that way | Applied |
| A run that stops writes a red page, and a page older than four days says so | An old green page would be worse than none | Applied |
| No rating, target price or view | The view is the owner's | Applied |

## Valuation workbook (stage 3)

| Choice | Reason | Status |
|---|---|---|
| AFFO is copied by hand from each company's release, one link a figure, and added up again by the program | It is not in the SEC's structured data. A sum that does not fit is shown, never repaired | Applied |
| The figures are called "read once" until a second reader has signed each row | The same reader cannot check itself | Applied |
| AMT's release was read at nasdaq.com | The company's own site refused the reader (HTTP 403). This was not worked around | Applied |
| Two methods: next year's AFFO times a multiple, and five years of AFFO at today's value as a check | Simple, and each part can be explained | Proposed, **the owner decides** |
| Three scenarios that change only revenue growth, the interest rate and the multiple | These matter most for companies with much debt and long contracts | Proposed, **the owner decides** |
| AFFO of 2026 is the middle of the company's own outlook. DLR gives none, so its last four quarters are used, less the net promote fee of the second quarter | One quarter times four would carry one-off effects | Proposed |
| The adjustments are put into nine groups | The companies use different words for the same thing. The printed words stay beside them | Proposed |
| Every assumption is blank, and a workbook that has been begun is never replaced | The assumptions are the owner's work | Applied |

## Month-end report (stage 3)

| Choice | Reason | Status |
|---|---|---|
| A PDF of three pages | Easy to send and print | Proposed |
| Nothing is written unless four sums fit: value, causes, companies and reasons for the difference | A report that does not add up should not exist | Applied |
| The score is of the whole count, not of the month | An error can start in one month and end in the next | Proposed |
| The commentary and sign-off are blank | They are a person's work | Applied |

## Libraries

| Library | Why |
|---|---|
| `openpyxl` | Writes the Excel workbook with live formulas |
| `reportlab` | Draws the PDF without a browser |
| `certifi`, `pytest`, `ruff` | Safe connections, tests, tidy code |

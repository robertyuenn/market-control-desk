# Decisions

**Every choice marked "proposed" is NOT yet confirmed by the project owner.** Only the owner can
confirm it.

## Price provider

Terms were read on 30 December 2026 on the providers' own pages. This is a plain reading, not legal
advice. The need: free, private use allowed, daily closes for 105 symbols, two years of history,
splits and dividends, and permission to keep the data.

| Provider, free plan | Limits | Splits and dividends | Keeping the data | Verdict |
|---|---|---|---|---|
| Alpaca Basic | 200 calls a minute, many symbols per call, history from 2016 ([plans](https://docs.alpaca.markets/docs/about-market-data-api)) | Yes, both | Stored copies are mentioned and must be deleted within 5 business days of the end of the agreement. No clause plainly grants storage ([agreement](https://files.alpaca.markets/disclosures/library/Alpaca+-+Market+Data+-+Master+Services+Agreement.pdf), 19 Oct 2026) | **Proposed, once Alpaca has answered the questions below** |
| Twelve Data Basic | 8 credits a minute, 800 a day, one per symbol, so about 14 minutes a day ([pricing](https://twelvedata.com/pricing)) | Not on the free plan | Allowed while subscribed; delete within 30 days after ([terms](https://twelvedata.com/terms), 28 Nov 2026) | Fallback, closes only |
| Tiingo Starter | 50 requests an hour, 1,000 a day, 500 symbols a month ([pricing](https://www.tiingo.com/about/pricing)) | Yes, both | **Forbidden**: section 1.6(a) allows no lasting storage of data or of results made from it ([terms](https://www.tiingo.com/tos), 3 Dec 2026) | Ruled out |
| Alpha Vantage | 25 requests a day ([support](https://www.alphavantage.co/support/)) | Paid only | Personal use; work for a financial firm counts as commercial ([terms](https://www.alphavantage.co/terms_of_service/)) | Ruled out: 105 symbols do not fit |

The Twelve Data pages were read by an AI helper and not read a second time.

### Open questions for Alpaca, to be answered in writing before relying on it

1. **Residence.** The website [terms](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf)
   say the service is intended for US residents only. The
   [paper trading page](https://docs.alpaca.markets/docs/paper-trading) says anyone in the world can
   open a paper-only account. May a person outside the US use the free data?
2. **Consolidated closes.** The paper trading page says paper-only accounts get IEX data only. The
   [FAQ](https://docs.alpaca.markets/docs/market-data-faq) says older consolidated (SIP) data needs
   no subscription. Does a paper-only account get daily SIP bars older than 15 minutes?
3. **Storage.** May the closes be kept in a private database on one computer?
4. **Use.** The agreement forbids using the data for a "net asset value". Is valuing a private
   practice portfolio allowed?
5. **Showing results.** May portfolio totals calculated from the closes be shown publicly?

IEX is one exchange, so its last price can differ from the official close. The desk therefore asks
for SIP data by name and stops if it is refused. It never falls back to IEX without saying so.

### Showing results in public

**Rule for now (proposed): nothing calculated from a provider's prices is made public.** A public
demo uses sample prices only. Returns count as prices: with one known price, they give all others.

| Provider | What its terms say about results made from the data |
|---|---|
| Alpaca | The agreement counts derived data as market data when the original can be worked out from it, and showing that on a website is redistribution. Totals that cannot be reversed are not clearly covered. The website terms forbid public display of content without written consent. **Unclear, so not allowed** |
| Twelve Data | Results that cannot be reversed may be made (2.2c). Outside display needs a plan or add-on that allows it (2.2b, 2.2e). A free public page is not mentioned. **Unclear, so not allowed** |
| Tiingo | Starter results may exist only in memory during the calculation (1.6a). Publishing analysis is barred except for permitted results (1.4h). **Not allowed on Starter** |
| Alpha Vantage | Personal, non-commercial and private use. No clause was found that allows public display. **Unclear, so not allowed** |

Alpaca's agreement also bars giving market data to AI tools that may keep it or learn from it. Real
prices should therefore not be pasted into an AI assistant.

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
| First price day | 2024-12-31 | Two years of history |
| Wait after the close | 150 minutes | Late corrections by the exchange |
| Look again at past prices | 5 sessions | Finds corrected closes. An older correction is not noticed |
| Unusual price move | 20% in a day, after splits | A person should look |
| First report loaded / checked | 2018 / 2023 | Older reports are not used later |
| Rounding | 3 of the smallest unit in the report | Printed sums are rounded |
| Unusual change in a figure | 50% from a year earlier | Gives 28 flags on the newest reports of 105 companies |
| Late report | 45 days for a quarter, 65 for a year | The SEC's 40 and 60 days, plus 5 |

## Daily run

| Choice | Reason | Status |
|---|---|---|
| The database is append-only, and a changed value becomes a new version | History is never changed silently | Applied |
| A day is "on schedule" only if done before the next market open | Later stages count on-time and late days apart | Proposed |
| Red days are tried again on every run | A failure should not become a silent gap | Applied |
| Nothing starts by itself | Only the owner may install the schedule. See [schedule.md](docs/schedule.md) | Applied |

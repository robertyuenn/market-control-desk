"""Brings SEC filings and tagged numbers into the store, downloading only what changed."""

import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from market_desk.errors import DeskError, SourceBlocked
from market_desk.sec_client import SecClient
from market_desk.settings import Company
from market_desk.store import Store

REPORTS = ("10-K", "10-Q")
AMENDED = ("10-K/A", "10-Q/A")
WATCHED = (*REPORTS, *AMENDED, "8-K", "8-K/A", "NT 10-K", "NT 10-Q")
WORKERS = 4

# Besides the tags in concepts.toml, these are used by the checks or to work a figure out.
EXTRA_TAGS = (
    "LiabilitiesAndStockholdersEquity",
    "MinorityInterest",
    "NetIncomeLossAttributableToNoncontrollingInterest",
    "NetIncomeLossAttributableToRedeemableNoncontrollingInterest",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
    "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityRedemptionValue",
    "RestrictedCash",
    "RestrictedCashCurrent",
    "RestrictedCashNoncurrent",
    "RestrictedCashAndCashEquivalents",
    "RestrictedCashAndCashEquivalentsAtCarryingValue",
    "RestrictedCashAndCashEquivalentsNoncurrent",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseExcludingExchangeRateEffect",
    "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations",
    "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsDisposalGroupIncludingDiscontinuedOperations",
)


@dataclass
class SecNews:
    """What one refresh brought in, and what went wrong."""

    new_filings: list[tuple[str, tuple]] = field(default_factory=list)
    changes: list[tuple[str, tuple]] = field(default_factory=list)
    refreshed: list[str] = field(default_factory=list)
    waiting: list[tuple[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def read_filings(submissions: dict) -> list[tuple]:
    """Return the filings we watch as (accession, form, filed, report date, document)."""
    recent = submissions["filings"]["recent"]
    names = ("accessionNumber", "form", "filingDate", "reportDate", "primaryDocument")
    rows = zip(*(recent[name] for name in names), strict=True)
    return [row for row in rows if row[1] in WATCHED]


def read_items(submissions: dict) -> dict[str, str]:
    """The item codes of each 8-K: which kinds of event the company says it reports."""
    recent = submissions["filings"]["recent"]
    codes = recent.get("items", [])
    rows = zip(recent["accessionNumber"], recent["form"], codes, strict=False)
    return {accn: items for accn, form, items in rows if form.startswith("8-K") and items}


def read_facts(raw: dict, tags: set[str], since: str, only: set[str] | None = None) -> dict:
    """Pick the tags we use from 10-K and 10-Q reports.

    With `only`, numbers are taken just from those accession numbers. That is how a partner's
    file is used: two companies that file one joint report share its accession number, and the
    SEC lists the numbers under one of them.
    """
    found = {}
    tagged = raw.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        for unit, rows in tagged.get(tag, {}).get("units", {}).items():
            for row in rows:
                if row["form"] not in (*REPORTS, *AMENDED) or row["end"] < since:
                    continue
                if only is not None and row["accn"] not in only:
                    continue
                key = (tag, unit, row.get("start", ""), row["end"], row["accn"])
                found[key] = (float(row["val"]), row["form"], row["filed"])
    return found


def newest_report(filings: list[tuple]) -> tuple | None:
    """The latest 10-K or 10-Q in a list of filings."""
    reports = [filing for filing in filings if filing[1] in REPORTS]
    return max(reports, key=lambda filing: (filing[2], filing[0]), default=None)


def refresh(
    store: Store, client: SecClient, companies: list[Company], tags: set[str], since: str, run: str
) -> SecNews:
    """Read every company's filing list, then the numbers of those with a new report.

    When the list of tags in use has changed, the copies already on this computer are read again.
    """
    news = SecNews()
    tags = tags | set(EXTRA_TAGS)
    tag_list = f"{since} {zlib.crc32(' '.join(sorted(tags)).encode()):08x}"
    reread = store.last_logged("tags") != tag_list

    def download(company: Company):
        """Runs in a worker: talks to the SEC, never to the database."""
        try:
            submissions = client.submissions(company.cik)
            if company.ticker not in submissions.get("tickers", []):
                raise DeskError(f"the SEC does not list {company.ticker} under {company.cik}.")
            filings, items = read_filings(submissions), read_items(submissions)
            reports = {filing[0] for filing in filings if filing[1] in (*REPORTS, *AMENDED)}
            fresh = bool(reports - held[company.cik])
            if not fresh and not reread:
                return filings, items, None

            def numbers(cik: int) -> dict:
                kept = None if fresh else client.cached_facts(cik)
                return kept or client.company_facts(cik)

            facts = read_facts(numbers(company.cik), tags, since)
            if company.co_cik:
                partner = numbers(company.co_cik)
                facts = read_facts(partner, tags, since, only=reports) | facts
            return filings, items, facts
        except SourceBlocked:
            raise
        except DeskError as error:
            return error

    held = {
        company.cik: {row[4] for row in store.facts(company.cik)}
        | {accn for accn in store.accessions(company.cik) if not _awaited(store, company.cik, accn)}
        for company in companies
    }
    with ThreadPoolExecutor(WORKERS) as pool:
        for company, result in zip(companies, pool.map(download, companies), strict=True):
            if isinstance(result, DeskError):
                news.errors.append(f"{company.ticker}: {result}")
                continue
            filings, items, facts = result
            store.save_items(company.cik, items)
            for filing in store.save_filings(company.cik, filings, run):
                news.new_filings.append((company.ticker, filing))
            if facts is not None:
                changes = store.save_facts(company.cik, facts, tags, run)
                news.changes += [(company.ticker, change) for change in changes]
            newest = newest_report(filings)
            if newest and newest[0] not in {row[4] for row in store.facts(company.cik)}:
                news.waiting.append((company.ticker, f"{newest[1]} for {newest[3]}, {newest[0]}"))
            elif facts is not None:
                news.refreshed.append(company.ticker)
    if reread and not news.errors:
        store.log(run, "", "tags", tag_list)
    return news


def _awaited(store: Store, cik: int, accn: str) -> bool:
    """True for the newest report while its numbers have not arrived."""
    newest = newest_report(store.filings(cik))
    return newest is not None and newest[0] == accn

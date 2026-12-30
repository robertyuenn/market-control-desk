"""Downloads company data from data.sec.gov, politely.

Rules kept here: a generic User-Agent with no personal details, at most 4 requests a second
(the desk's own limit is 5), and a full stop if the SEC refuses. Nothing is fetched from
www.sec.gov, which refused this User-Agent when tested on 30 December 2026.
"""

import gzip
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

from market_desk.errors import DeskError
from market_desk.web import http_get

USER_AGENT = "research-script/0.1"
BASE = "https://data.sec.gov"
MIN_GAP_SECONDS = 0.25


def sec_get(url: str) -> bytes:
    """Read one SEC page with the generic User-Agent."""
    return http_get(url, {"User-Agent": USER_AGENT})


class SecClient:
    """Fetches submissions (the list of filings) and companyfacts (every tagged number)."""

    def __init__(self, cache: Path, get: Callable[[str], bytes] = sec_get, gap=MIN_GAP_SECONDS):
        self.cache, self.get, self.gap = cache, get, gap
        self.requests = 0
        self._next_start = 0.0
        self._lock = threading.Lock()

    def _wait_for_turn(self) -> None:
        """Space out the starts of requests, across all workers together."""
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_start)
            self._next_start = start + self.gap
            self.requests += 1
        time.sleep(max(0.0, start - now))

    def _fetch(self, url: str) -> dict:
        self._wait_for_turn()
        body = self.get(url)
        try:
            return json.loads(body)
        except ValueError:
            raise DeskError(f"{url} did not return valid JSON.") from None

    def submissions(self, cik: int) -> dict:
        """The company's details and its most recent filings. Small, so fetched on every run."""
        return self._fetch(f"{BASE}/submissions/CIK{cik:010d}.json")

    def company_facts(self, cik: int) -> dict:
        """Every number the company has tagged. Large, so fetched only after a new report."""
        facts = self._fetch(f"{BASE}/api/xbrl/companyfacts/CIK{cik:010d}.json")
        self.cache.mkdir(parents=True, exist_ok=True)
        path = self.cache / f"CIK{cik:010d}.json.gz"
        part = path.with_suffix(".part")
        part.write_bytes(gzip.compress(json.dumps(facts).encode(), mtime=0))
        part.replace(path)
        return facts

    def cached_facts(self, cik: int) -> dict | None:
        """The last download kept on this computer, or None."""
        path = self.cache / f"CIK{cik:010d}.json.gz"
        return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else None

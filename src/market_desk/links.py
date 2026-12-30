"""Links that a person can open."""


def filing_link(cik: int, accn: str) -> str:
    """The filing's own page at the SEC, for a person to open in a browser."""
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"

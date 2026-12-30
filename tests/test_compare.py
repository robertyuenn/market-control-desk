"""The comparison with official closes: right counts, and no price in what it prints."""

from market_desk.compare import compare

DAY = "2026-12-01"


def test_counts_and_names_but_no_price():
    official = [("ONE", DAY, 200.0), ("TWO", DAY, 100.0), ("SIX", DAY, 50.0), ("GONE", DAY, 9.0)]
    held = {("ONE", DAY): 200.0, ("TWO", DAY): 100.15, ("SIX", DAY): 50.15}
    text = "\n".join(compare(official, held, 0.002))
    assert "Compared 3 closes. Not held: GONE 2026-12-01." in text
    assert "Exactly the same: 1 (33%)" in text
    assert "More than 0.10% apart: 2 (67%)" in text
    assert "Over the limit of 0.20%: SIX 2026-12-01" in text
    assert not any(price in text for price in ("200.0", "100.15", "50.15"))


def test_no_case_found_does_not_mean_never():
    official = [("ONE", f"2026-12-{day:02}", 10.0) for day in range(1, 31)]
    held = {(who, day): close for who, day, close in official}
    assert "can still be up to 10.0%" in compare(official, held, 0.002)[-1]
    assert compare([], {}, 0.002) == ["Compared 0 closes. Not held: none."]

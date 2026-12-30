"""History can be added to, never changed."""

import sqlite3

import pytest
from helpers import open_store

from market_desk.errors import DeskError


@pytest.mark.parametrize("change", ["UPDATE price SET close = 1", "DELETE FROM price"])
def test_the_database_refuses_to_change_history(tmp_path, change):
    store = open_store(tmp_path)
    store.save_price("ONE", "2026-12-01", 10.0, 5.0, "r1")
    with pytest.raises(sqlite3.IntegrityError, match="never changed"):
        store.db.execute(change)


def test_a_changed_price_is_a_new_version_and_a_correction(tmp_path):
    store = open_store(tmp_path)
    assert store.save_price("ONE", "2026-12-01", 10.0, 5.0, "r1") is None
    assert store.save_price("ONE", "2026-12-01", 10.0, 5.0, "r2") is None
    assert store.save_price("ONE", "2026-12-01", 11.0, 5.0, "r3") == 10.0
    assert store.prices_on("2026-12-01") == {"ONE": (11.0, 5.0)}
    assert store.corrections() == [("price", "ONE 2026-12-01", 10.0, 11.0)]
    assert store.db.execute("SELECT COUNT(*) FROM price").fetchone() == (2,)


def test_a_fact_that_changes_or_disappears_is_recorded(tmp_path):
    store = open_store(tmp_path)
    one, two = ("A", "USD", "", "2025-12-31", "x"), ("A", "USD", "", "2024-12-31", "x")
    rest = ("10-K", "2026-02-01")
    assert store.save_facts(1, {one: (5.0, *rest), two: (4.0, *rest)}, {"A"}, "r1") == []
    assert store.save_facts(1, {one: (6.0, *rest)}, {"A"}, "r2") == [
        (one, 5.0, 6.0),
        (two, 4.0, None),
    ]
    assert [row[5] for row in store.facts(1)] == [6.0]
    assert store.save_facts(1, {one: (6.0, *rest)}, {"A"}, "r3") == []


def test_dropping_a_tag_from_the_rules_is_not_a_correction(tmp_path):
    store = open_store(tmp_path)
    key = ("Old", "USD", "", "2025-12-31", "x")
    store.save_facts(1, {key: (5.0, "10-K", "2026-02-01")}, {"Old"}, "r1")
    assert store.save_facts(1, {}, {"New"}, "r2") == []


def test_sample_and_real_prices_can_never_share_a_file(tmp_path):
    open_store(tmp_path, "sample").close()
    with pytest.raises(DeskError, match="cannot also take 'massive'"):
        open_store(tmp_path, "massive")

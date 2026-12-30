"""The Alpaca adapter, on made-up replies in the documented format. No key, no network."""

import json
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from market_desk.errors import DeskError, SourceBlocked
from market_desk.prices import AlpacaSource, open_source, read_env

FIRST, LAST = date(2026, 12, 1), date(2026, 12, 2)


def test_bars_follow_every_page_and_use_new_york_dates():
    pages = [
        {"bars": {"ONE": [{"t": "2026-12-01T05:00:00Z", "c": 10.5, "v": 100}]},
         "next_page_token": "more"},
        {"bars": {"TWO": [{"t": "2026-12-02T05:00:00Z", "c": 20.5, "v": 200}]},
         "next_page_token": None},
    ]  # fmt: skip
    asked = []

    def get(url, headers):
        asked.append(parse_qs(urlparse(url).query))
        return json.dumps(pages[len(asked) - 1]).encode()

    bars = AlpacaSource("k", "s", get).bars(["ONE", "TWO"], FIRST, LAST)
    assert [(bar.symbol, bar.day, bar.close) for bar in bars] == [
        ("ONE", FIRST, 10.5),
        ("TWO", LAST, 20.5),
    ]
    assert (asked[0]["feed"], asked[0]["adjustment"]) == (["sip"], ["raw"])
    assert asked[1]["page_token"] == ["more"]


def test_actions_are_cut_to_the_ex_dates_asked_for():
    reply = {"corporate_actions": {
        "forward_splits": [{"symbol": "ONE", "ex_date": "2026-12-01", "new_rate": 4,
                            "old_rate": 1}],
        "cash_dividends": [
            {"symbol": "TWO", "ex_date": "2026-12-02", "rate": 0.5},
            {"symbol": "TWO", "ex_date": "2026-12-02", "rate": 1.0},
            {"symbol": "TWO", "ex_date": "2027-03-02", "rate": 0.5},
        ],
    }}  # fmt: skip
    source = AlpacaSource("k", "s", lambda url, headers: json.dumps(reply).encode())
    actions = source.actions(["ONE", "TWO"], FIRST, LAST)
    assert [(a.symbol, a.kind, a.amount) for a in actions] == [
        ("ONE", "split", 4.0),
        ("TWO", "dividend", 1.5),
    ]


def test_a_refusal_never_falls_back_and_never_shows_the_key():
    def get(url, headers):
        raise SourceBlocked("refused (HTTP 403).")

    with pytest.raises(SourceBlocked, match="does not fall back") as caught:
        AlpacaSource("my-key", "my-secret", get).bars(["ONE"], FIRST, LAST)
    assert "my-" not in str(caught.value)


def test_an_empty_key_stops_with_a_clear_message(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# note\nALPACA_KEY_ID='abc'\nALPACA_SECRET_KEY=\n")
    assert read_env(env)["ALPACA_KEY_ID"] == "abc"
    with pytest.raises(DeskError, match="is empty in .env"):
        open_source("alpaca", env)

"""The Massive adapter, on made-up replies in the documented format. No key, no network."""

import json
from datetime import date, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from market_desk.errors import DeskError, NotReady, SourceBlocked
from market_desk.prices import Event, MassiveSource, load_events, open_source, read_env
from market_desk.sessions import NEW_YORK, is_session
from market_desk.settings import CONFIG

FIRST, LAST = date(2026, 12, 1), date(2026, 12, 2)


def stamp(day, hour=20):
    return int(datetime(day.year, day.month, day.day, hour, tzinfo=NEW_YORK).timestamp() * 1000)


def market(day, **closes):
    rows = [{"T": name, "c": close, "v": 100.5, "t": stamp(day)} for name, close in closes.items()]
    return {"status": "OK", "adjusted": False, "resultsCount": len(rows), "results": rows}


class Web:
    """Gives the prepared answers in turn. A number, or a number and words, is a refusal."""

    def __init__(self, *answers):
        self.answers, self.asked, self.waits, self.time = list(answers), [], [], 0.0

    def get(self, url, headers):
        self.asked.append((url, headers))
        answer = self.answers.pop(0)
        if not isinstance(answer, dict):
            code, said = answer if isinstance(answer, tuple) else (answer, "")
            raise SourceBlocked(f"refused (HTTP {code}).", code, said)
        return json.dumps(answer).encode()

    def wait(self, seconds):
        self.waits.append(seconds)
        self.time += seconds

    def source(self, today=LAST, known=()):
        clock = lambda: self.time  # noqa: E731
        return MassiveSource("my-key", self.get, self.wait, clock, lambda: today, known)


def test_one_call_a_day_unadjusted_and_only_our_names():
    web = Web(market(FIRST, ONE=10.5, OTHER=1.0), market(LAST, ONE=11.0))
    bars = web.source().bars(["ONE"], [FIRST, LAST])
    assert [(bar.symbol, bar.day, bar.close) for bar in bars] == [
        ("ONE", FIRST, 10.5),
        ("ONE", LAST, 11.0),
    ]
    url, headers = web.asked[0]
    assert urlparse(url).path.endswith("/stocks/2026-12-01")
    assert parse_qs(urlparse(url).query) == {"adjusted": ["false"]}
    assert headers == {"Authorization": "Bearer my-key"}
    assert web.waits == [12.5]  # under five calls a minute


def test_the_time_stamp_may_be_four_or_eight_in_the_evening():
    """Massive moved it from 16:00 to 20:00 New York time on 7 December 2026."""
    old = market(FIRST, ONE=10.5)
    old["results"][0]["t"] = stamp(FIRST, 16)
    assert Web(old).source().bars(["ONE"], [FIRST])[0].day == FIRST
    with pytest.raises(DeskError, match="answered 2026-12-02"):
        Web(market(LAST, ONE=1.0)).source().bars(["ONE"], [FIRST])


def test_split_adjusted_prices_are_refused():
    with pytest.raises(DeskError, match="split-adjusted"):
        Web({**market(FIRST, ONE=10.5), "adjusted": True}).source().bars(["ONE"], [FIRST])


TOO_EARLY = (403, "Attempted to request today's data before end of day. Please upgrade your plan")
OUTSIDE = (403, "Your plan doesn't include this data timeframe.")


@pytest.mark.parametrize(
    "answer", [TOO_EARLY, OUTSIDE, {"status": "OK", "adjusted": False, "resultsCount": 0}]
)
def test_the_newest_day_may_not_be_ready(answer):
    with pytest.raises(NotReady):
        Web(answer).source().bars(["ONE"], [LAST])


def test_a_day_outside_the_plan_is_not_called_not_ready():
    with pytest.raises(DeskError, match="older than the free plan") as caught:
        Web(OUTSIDE).source(date(2028, 12, 20)).bars(["ONE"], [LAST])
    assert not isinstance(caught.value, NotReady)


def test_a_refusal_for_another_reason_is_not_taken_for_not_ready():
    for answer in (403, (403, "Unknown API key")):
        with pytest.raises(SourceBlocked):
            Web(answer).source().bars(["ONE"], [LAST])


def test_the_limit_is_waited_out_once():
    web = Web(429, market(LAST, ONE=1.0))
    assert len(web.source().bars(["ONE"], [LAST])) == 1
    assert 61 in web.waits
    with pytest.raises(SourceBlocked):
        Web(429, 429).source().bars(["ONE"], [LAST])


def test_a_wrong_key_says_so_without_showing_it():
    with pytest.raises(SourceBlocked, match="Check MASSIVE_API_KEY") as caught:
        Web(401).source().bars(["ONE"], [LAST])
    assert "my-key" not in str(caught.value)


def dividend(number, who, day, amount, **more):
    return {"id": number, "ticker": who, "ex_dividend_date": day, "cash_amount": amount, **more}


def test_splits_and_dividends_follow_every_page():
    split = {"ticker": "ONE", "execution_date": "2026-12-01", "split_from": 1, "split_to": 4}
    more = "https://api.massive.com/stocks/v1/dividends?cursor=x"
    one = dividend("a", "TWO", "2026-12-02", 0.5, currency="USD")
    other = dividend("b", "TWO", "2026-12-02", 1)
    web = Web({"results": [split]}, {"results": [one], "next_url": more}, {"results": [one, other]})
    actions = web.source().actions(["ONE", "TWO"], FIRST, LAST)
    assert [(a.symbol, a.kind, a.amount) for a in actions] == [
        ("ONE", "split", 4.0),
        ("TWO", "dividend", 1.5),
    ]
    query = parse_qs(urlparse(web.asked[0][0]).query)
    assert query["ticker.any_of"] == ["ONE,TWO"]
    assert query["execution_date.gte"] == ["2026-12-01"]


def test_the_key_is_never_sent_to_another_address():
    web = Web({"results": []}, {"results": [], "next_url": "https://elsewhere.example/x"})
    with pytest.raises(DeskError, match="another address"):
        web.source().actions(["ONE"], FIRST, LAST)
    assert len(web.asked) == 2


def test_a_dividend_in_another_currency_stops_the_run():
    web = Web({"results": []}, {"results": [dividend("a", "ONE", "2026-12-02", 1, currency="CAD")]})
    with pytest.raises(DeskError, match="CAD"):
        web.source().actions(["ONE"], FIRST, LAST)


def test_an_empty_key_stops_with_a_clear_message(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# note\nMASSIVE_API_KEY=\n")
    with pytest.raises(DeskError, match="is empty in .env"):
        open_source("massive", env)
    env.write_text("MASSIVE_API_KEY='abc'\n")
    assert read_env(env)["MASSIVE_API_KEY"] == "abc"
    assert "abc" not in repr(open_source("massive", env))


def test_a_checked_event_replaces_what_the_source_lists():
    """The source calls a spin-off a split of 1.061. One new share for four old, closing at 40."""
    wrong = {"ticker": "ONE", "execution_date": "2026-12-01", "split_from": 1, "split_to": 1.061}
    web = Web({"results": [wrong]}, {"results": []}, market(FIRST, NEW=40.0, ONE=9.0))
    known = [
        Event("ONE", FIRST, 1.0, "NEW", 0.25),
        Event("ELSE", FIRST, 0.5, "", 0.0),  # not a share we follow
        Event("ONE", date(2026, 1, 2), 0.5, "", 0.0),  # outside the days asked for
    ]
    found = web.source(known=known).actions(["ONE"], FIRST, LAST)
    assert [(one.kind, one.amount) for one in found] == [("split", 1.0), ("spinoff", 10.0)]


def test_a_new_company_without_a_price_stops_the_run():
    web = Web({"results": []}, {"results": []}, market(FIRST, ONE=9.0))
    with pytest.raises(DeskError, match="no price for NEW"):
        web.source(known=[Event("ONE", FIRST, 1.0, "NEW", 0.25)]).actions(["ONE"], FIRST, LAST)


def test_every_checked_event_is_a_trading_day_and_names_its_source():
    events = load_events()
    assert events and all(is_session(one.day) for one in events)
    assert all(one.split != 1 or one.child for one in events)
    text = (CONFIG / "events.csv").read_text().splitlines()[1:]
    assert all("https://" in line for line in text)

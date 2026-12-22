"""The bounded paper runner end to end over HTTP mocks: entry, restart, deadline review, exit, outages and foreign activity."""
import json
import multiprocessing as mp
from datetime import timedelta

import pandas as pd
import pytest
from fakes import FakeExchange, SteppingClock

from horizonlab.adapters import live_gate
from horizonlab.adapters.common import Bar
from horizonlab.adapters.feed import PollingFeed
from horizonlab.adapters.lease import LeaseHeld, LeaseLost, LeaseStore
from horizonlab.adapters.live_gate import GateFacts, LiveRefused, require_live
from horizonlab.adapters.paper import NotReady, PaperRunner, check_connection, connect, paper_run_id
from horizonlab.config import Category, Settings
from horizonlab.data.cache import ParquetCache
from horizonlab.models import BrokerTimeout, Quote
from horizonlab.strategies import Regime, Signal
from horizonlab.util import D, utc

KEYS = dict(alpaca_paper_key_id="PKTEST", alpaca_paper_secret_key="secret", binance_testnet_api_key="k" * 64, binance_testnet_secret="s" * 64,
            oanda_practice_token="token-token", oanda_practice_account_id="101-001-1-001")
# venue: symbol, price path (before and after the entry day), first review of the test (UTC)
CASES = {"alpaca": ("SPY", 500, utc(2024, 4, 2, 19, 30)), "binance": ("BTC/USDT", 60000, utc(2024, 4, 2, 23, 30)), "oanda": ("EUR_USD", "1.08", utc(2024, 4, 2, 20, 30))}


class Script:
    """One SHORT entry at the first review, thesis always intact."""

    def __init__(self, price):
        self.price, self.used = float(D(price)), False

    def scan(self, sym, cat, session, bar, kv, put):
        if cat != Category.SHORT or self.used:
            return Regime.BULL_TREND, {}, Signal("ema_adx", 0, "NO_TREND"), None
        self.used = True
        return Regime.BULL_TREND, {}, Signal("ema_adx", 1, "TREND_UP", stop_distance=self.price * 0.02, thesis="scripted", invalidation="scripted"), None

    def thesis(self, t, session, bar):
        return False, "", {}


def runner(venue, tmp_path, ex, clock, **kw):
    v = connect(venue, Settings(_env_file=None, **KEYS), transport=ex)
    return PaperRunner(v, tmp_path, symbols=(CASES[venue][0],), clock=clock, sleep=clock.sleep, history_days=20, log=lambda m: None, **kw)


def begin(r, script, until):
    eng = r.start(until)
    eng.signals = script
    eng.cfg = eng.cfg.model_copy(update={"entry_gate": False})
    return eng


def drive(r, clock, until, step=600):
    while clock.now() < until:
        r.cycle()
        clock.sleep(min(step, max(1, (until - clock.now()).total_seconds())))
    r.cycle()


@pytest.mark.parametrize("venue", CASES)
def test_entry_restart_and_scheduled_exit(venue, tmp_path):
    sym, px, review = CASES[venue]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    r, script = runner(venue, tmp_path, ex, clock), Script(px)
    end = review + timedelta(days=3)
    eng = begin(r, script, end)
    drive(r, clock, review + timedelta(minutes=3), step=60)
    tr = next(iter(eng.trades.values()))
    assert tr.status == "OPEN" and tr.original_deadline > review
    assert eng.value(next(iter(eng.ledger.sleeves)))["exposure"] <= 10
    assert [x["status"] for x in eng.store.all("SELECT status FROM reconciliations")].count("MISMATCH") == 0
    r.stop("test")
    n_orders = len(ex.orders)

    r2 = runner(venue, tmp_path, ex, clock)                     # a new process
    eng = begin(r2, script, end)
    assert eng.trades[tr.trade_id].status == "OPEN" and len(ex.orders) == n_orders
    drive(r2, clock, tr.original_deadline + timedelta(minutes=5))
    t = eng.trades[tr.trade_id]
    assert t.status == "CLOSED" and t.exit_reason in ("PLANNED_DEADLINE", "REVISED_DEADLINE")
    if venue != "binance":
        assert ex.pos.get(sym, 0) == 0
    row = eng.store.one("SELECT COUNT(*) n FROM extension_reviews")
    assert row["n"] == 1
    book = eng.store.all("SELECT * FROM forecasts WHERE kind='paper issued'")
    assert book and all(x["known_at"] >= x["issued_at"] for x in book)
    sc = eng.store.all("SELECT s.known_at, f.matures_at, f.model, s.status FROM forecast_scores s JOIN forecasts f USING(forecast_id)")
    assert sc and all(x["known_at"] >= x["matures_at"] and (x["model"], x["status"]) == ("zero", "SCORED") for x in sc)      # ridge abstains on 20 days of history
    r2.stop("test")
    assert eng.store.one("SELECT status FROM runs")[0].startswith("stopped at")
    rep = r2.report()
    assert rep["ledger_order_states"]["FILLED"] == 2 and "MISMATCH" not in rep["reconciliations"]


def test_oanda_run_with_100_dollars_uses_them_and_keeps_its_own_ledger(tmp_path):
    sym, px, review = CASES["oanda"]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex, script, end = FakeExchange(clock, px), Script(px), review + timedelta(days=3)
    r = runner("oanda", tmp_path, ex, clock, budget_usd=D(100), run_id=paper_run_id("oanda", D(100)))
    eng = begin(r, script, end)
    drive(r, clock, review + timedelta(minutes=3), step=60)
    tr = next(iter(eng.trades.values()))
    used = eng.value(next(iter(eng.ledger.sleeves)))["exposure"]
    assert tr.status == "OPEN" and 10 < used <= 100
    row = eng.store.one("SELECT run_id, label, multiplier FROM runs")
    assert tuple(row) == ("paper-oanda-100", "Paper: oanda sandbox, $100 per instrument", "10")
    r.stop("test")
    with pytest.raises(NotReady, match=r"created with \$100 per instrument, not \$10"):
        runner("oanda", tmp_path, ex, clock, budget_usd=D(10), run_id="paper-oanda-100").start(end)
    with pytest.raises(NotReady, match="One account serves one profile"):
        runner("oanda", tmp_path, ex, clock).start(end)                 # the $10 run may not start while this one holds a position
    r2 = runner("oanda", tmp_path, ex, clock, run_id="paper-oanda-100")  # without an amount, as the admin commands do: the stored one stays
    eng = begin(r2, script, end)
    assert next(iter(eng.ledger.sleeves.values())).cap_usd == 100
    drive(r2, clock, tr.original_deadline + timedelta(minutes=5))
    assert eng.trades[tr.trade_id].status == "CLOSED" and ex.pos.get(sym, 0) == 0
    r2.stop("test")
    assert "MISMATCH" not in r2.report()["reconciliations"]


def test_account_must_cover_the_whole_amount(tmp_path):
    clock = SteppingClock(CASES["oanda"][2] - timedelta(minutes=20))
    ex = FakeExchange(clock, CASES["oanda"][1])
    with pytest.raises(NotReady, match="the profile needs 100000000"):
        runner("oanda", tmp_path, ex, clock, budget_usd=D(100_000_000)).start(clock.now())
    assert not ex.orders


def test_lost_reply_keeps_funds_reserved_and_is_reconciled(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=2))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    eng = begin(r, Script(px), review + timedelta(days=1))
    ex.lose_reply_on_post = 1
    drive(r, clock, review + timedelta(seconds=30), step=10)
    tr = next(iter(eng.trades.values()))
    assert tr.status == "OPEN" and len(ex.orders) == 1
    states = [x["state"] for x in eng.store.all("SELECT state FROM order_events ORDER BY seq")]
    assert "UNKNOWN" in states and states[-1] == "FILLED"
    r.stop("test")


def test_unknown_outside_order_blocks_entries_and_is_left_alone(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    eng = begin(r, Script(px), review + timedelta(days=1))
    ex.place("somebody-else", sym, "BUY", D(2), None)
    drive(r, clock, review + timedelta(minutes=2), step=60)
    kinds = {x["kind"] for x in eng.store.all("SELECT kind FROM incidents")}
    assert {"UNKNOWN_ACTIVITY", "RECONCILIATION_MISMATCH"} <= kinds and eng.blocked
    assert not eng.trades and ex.pos[sym] == 2 and ex.orders["somebody-else"].state == "FILLED"
    assert eng.store.one("SELECT COUNT(*) FROM decisions WHERE reason_code='RECONCILIATION_REVIEW'")[0] == 1
    r.stop("test")


def test_account_with_foreign_holdings_is_refused(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    ex.pos[sym] = D(1)
    with pytest.raises(NotReady, match="never claimed"):
        runner("alpaca", tmp_path, ex, clock).start(review)
    assert not ex.orders
    ex.pos.clear()
    r = runner("alpaca", tmp_path, ex, clock)                   # the failed start released its lease
    r.start(review)
    r.stop("test")


def test_outage_blocks_entries_and_the_feed_reconnects(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=10))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    r.venue_sleep = None
    eng = begin(r, Script(px), review + timedelta(days=1))
    clock.t = review - timedelta(minutes=1)
    down = {"on": True}
    real = r.venue.quote
    r.venue.quote = lambda s: (_ for _ in ()).throw(BrokerTimeout("no route")) if down["on"] else real(s)
    drive(r, clock, review + timedelta(minutes=2), step=20)
    assert r.feed.status(sym, 120)["status"] == "DISCONNECTED" and not eng.trades
    assert eng.store.one("SELECT COUNT(*) FROM decisions WHERE reason_code='STALE_QUOTE'")[0] == 1
    down["on"] = False
    clock.sleep(400)
    r.cycle()
    st = r.feed.status(sym, 120)
    assert st["status"] == "OK" and st["reconnects"] == 1
    r.stop("test")


def test_lost_lease_stops_the_process_before_anything_is_sent(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=2))
    ex = FakeExchange(clock, px)
    t = {"now": 1000.0}
    r = runner("alpaca", tmp_path, ex, clock, lease_clock=lambda: t["now"])
    begin(r, Script(px), review + timedelta(days=1))
    with pytest.raises(LeaseHeld):
        runner("alpaca", tmp_path, ex, clock, lease_clock=lambda: t["now"], run_id="second").start(review)
    t["now"] += 500                                             # this process slept through its lease
    with pytest.raises(LeaseLost):
        drive(r, clock, review + timedelta(minutes=1), step=30)
    assert not ex.orders


def test_one_account_serves_one_profile(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=2))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    begin(r, Script(px), review + timedelta(days=1))
    drive(r, clock, review + timedelta(seconds=40), step=20)
    r.stop("test")
    with pytest.raises(NotReady, match="One account serves one profile"):
        runner("alpaca", tmp_path, ex, clock, run_id="other").start(review)


def test_bounded_run_and_connection_check(tmp_path):
    clock = SteppingClock(utc(2024, 4, 2, 15))
    ex = FakeExchange(clock, 500)
    r = runner("alpaca", tmp_path, ex, clock)
    r.poll_s = 60
    out = r.run(minutes=5)
    assert clock.now() <= utc(2024, 4, 2, 15, 7) and not ex.orders and out["feeds"]["SPY"]["status"] == "OK"
    chk = check_connection(connect("alpaca", Settings(_env_file=None, **KEYS), transport=ex), ("SPY",), clock.now())
    assert chk["ok"] and not ex.orders
    ex.down = 99
    bad = connect("oanda", Settings(_env_file=None, **KEYS), transport=ex)
    import horizonlab.adapters.common as c
    c.time.sleep, keep = (lambda s: None), c.time.sleep
    try:
        res = check_connection(bad, ("EUR_USD",), clock.now())
    finally:
        c.time.sleep = keep
    assert not res["ok"] and not res["steps"]["account"]["ok"]


# --- feed ------------------------------------------------------------------------------------------------------------
class BarVenue:
    name = "fake"

    def __init__(self):
        self.out = []

    def bars(self, s, a, b):
        return self.out

    def quote(self, s):
        return Quote(s, self.at, D(1), D(1), D(1), "fake")


def bar(t, c="100"):
    return Bar(t, t + 1800, c, c, c, c, "1")


def test_feed_detects_duplicate_missing_late_and_corrected_bars(tmp_path):
    clock, v = SteppingClock(utc(2024, 4, 2, 12)), BarVenue()
    f = PollingFeed(v, ParquetCache(tmp_path), "t", ["BTC/USDT"], 5, clock.now)
    t0 = int(utc(2024, 4, 2, 8).timestamp())
    v.out = [bar(t0), bar(t0 + 1800)]
    assert len(f.fetch_bars("BTC/USDT")) == 2
    v.out = [bar(t0 + 1800), bar(t0 + 4 * 1800)]                # one repeat, two bars never arrived
    f.fetch_bars("BTC/USDT")
    v.out = [bar(t0 + 2 * 1800), bar(t0, "101")]                # one arrives late, one stored bar changed at the provider
    assert f.fetch_bars("BTC/USDT") == []
    c = f.state["BTC/USDT"].counts
    assert (c["bars"], c["duplicates"], c["missing"], c["late"], c["corrections"]) == (4, 1, 2, 1, 1)
    d = f.data("BTC/USDT")
    assert len(d) == 4 and d.c[0] == 100                        # the first record stays, the correction is kept beside it
    v.out = [bar(int(clock.now().timestamp()) - 600)]
    assert f.fetch_bars("BTC/USDT") == []                       # an unfinished bar is never stored


def test_closed_market_is_not_a_failed_feed(tmp_path):
    clock, v = SteppingClock(utc(2024, 4, 6, 12)), BarVenue()   # a Saturday
    v.at = utc(2024, 4, 5, 19, 59)
    f = PollingFeed(v, ParquetCache(tmp_path), "t", ["SPY", "BTC/USDT"], 5, clock.now)
    f.poll_quote("SPY"), f.poll_quote("BTC/USDT")
    assert f.status("SPY", 120)["status"] == "CLOSED" and f.status("BTC/USDT", 120)["status"] == "STALE"


# --- writer lease ----------------------------------------------------------------------------------------------------
def _grab(path, q):
    try:
        LeaseStore(path).acquire("acct", ttl=60)
        q.put("won")
    except LeaseHeld:
        q.put("refused")


def test_only_one_of_many_processes_becomes_the_writer(tmp_path):
    LeaseStore(tmp_path / "l.sqlite")
    ctx, ps = mp.get_context("fork"), []
    q = ctx.Queue()
    for _ in range(6):
        ps.append(ctx.Process(target=_grab, args=(tmp_path / "l.sqlite", q)))
        ps[-1].start()
    got = sorted(q.get(timeout=20) for _ in ps)
    [p.join() for p in ps]
    assert got == ["refused"] * 5 + ["won"]


def test_expired_lease_is_never_revived(tmp_path):
    t = {"now": 0.0}
    st = LeaseStore(tmp_path / "l.sqlite", lambda: t["now"])
    a = st.acquire("acct", ttl=10)
    t["now"] = 5
    a.renew()
    t["now"] = 14
    a.check()
    t["now"] = 100
    b = st.acquire("acct", ttl=10)
    assert b.fence == a.fence + 1
    with pytest.raises(LeaseLost):
        a.check()
    a.release()                                                 # the old owner cannot release the new lease
    b.check()


# --- live gate -------------------------------------------------------------------------------------------------------
GOOD = dict(live_trading=True, confirm_live_trading="I_ACCEPT_RISK", alpaca_live_key_id="AKLIVE", alpaca_live_secret_key="lsecret", alpaca_paper_key_id="PKPAPER",
            alpaca_paper_secret_key="psecret", live_account_allowlist="alpaca:123", live_verified_eligibility="alpaca")
FACTS = GateFacts(True, "123", "https://api.alpaca.markets", True, True)


def test_live_is_refused_as_shipped_even_when_everything_else_is_right():
    with pytest.raises(LiveRefused) as e:
        require_live("alpaca", Settings(_env_file=None, **GOOD), FACTS)
    assert e.value.failures == ["live capability of alpaca is disabled in this release"]


@pytest.mark.parametrize("change,facts,why", [
    ({}, {"cli_live": False}, "command line"), ({"live_trading": False}, {}, "LIVE_TRADING"), ({"confirm_live_trading": "yes"}, {}, "CONFIRM_LIVE_TRADING"),
    ({"alpaca_live_secret_key": None}, {}, "live credentials are missing"), ({"alpaca_paper_key_id": "AKLIVE"}, {}, "are the same"),
    ({"live_account_allowlist": "alpaca:999"}, {}, "ALLOWLIST"), ({}, {"endpoint": "https://paper-api.alpaca.markets"}, "not the live endpoint"),
    ({}, {"endpoint": "http://api.alpaca.markets"}, "not the live endpoint"), ({"live_verified_eligibility": ""}, {}, "eligibility"), ({}, {"reconciliation_ok": False}, "reconciliation")])
def test_every_single_missing_condition_fails_closed(monkeypatch, change, facts, why):
    monkeypatch.setitem(live_gate.LIVE_CAPABILITY, "alpaca", True)          # mock only
    s, f = Settings(_env_file=None, **{**GOOD, **change}), GateFacts(**{**FACTS.__dict__, **facts})
    bad = live_gate.failures("alpaca", s, f)
    assert len(bad) == 1 and why in bad[0]
    require_live("alpaca", Settings(_env_file=None, **GOOD), FACTS)         # with every condition met the mock gate opens


_ = (pd, json)

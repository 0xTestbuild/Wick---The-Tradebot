"""Shadow mode end to end over HTTP mocks: live prices are read, every order and fill stays in this process."""
import ast
import json
from datetime import timedelta
from pathlib import Path

import pytest
from fakes import FakeExchange, SteppingClock
from test_paper_runner import CASES, Script, begin, drive

from horizonlab import cli
from horizonlab.adapters import shadow
from horizonlab.adapters.common import EndpointRefused, MissingCredentials
from horizonlab.adapters.lease import LeaseHeld
from horizonlab.adapters.paper import connect
from horizonlab.adapters.shadow import ShadowRunner, ShadowSettings, connect_shadow
from horizonlab.config import Settings
from horizonlab.db import ModeMismatch, Store, open_readonly
from horizonlab.models import BrokerReject, OrderRequest, OrderState
from horizonlab.reporting.read import Reader
from horizonlab.reporting.story import mode_sentence
from horizonlab.util import D, parse_iso, utc

KEYS = dict(alpaca_shadow_key_id="PKSHADOW", alpaca_shadow_secret_key="secret", oanda_shadow_token="token-token", oanda_shadow_account_id="101-001-1-001")


def venue(name, ex, clock):
    return connect_shadow(name, clock.now, ShadowSettings(_env_file=None, **KEYS), transport=ex)


def runner(name, tmp_path, ex, clock, symbol=None, **kw):
    return ShadowRunner(venue(name, ex, clock), tmp_path, symbols=(symbol or CASES[name][0],), clock=clock, sleep=clock.sleep, history_days=20, log=lambda m: None, **kw)


def nothing_left(ex):
    """The mock venue saw reads only, and holds nothing."""
    assert ex.requests and {m for m, *_ in ex.requests} == {"GET"}
    assert not ex.orders and not ex.pos and not ex.tx


@pytest.mark.parametrize("name", CASES)
def test_entry_restart_and_exit_without_any_order_leaving(name, tmp_path):
    sym, px, review = CASES[name]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    r, script, end = runner(name, tmp_path, ex, clock), Script(px), review + timedelta(days=3)
    eng = begin(r, script, end)
    drive(r, clock, review + timedelta(minutes=3), step=60)
    tr = next(iter(eng.trades.values()))
    assert tr.status == "OPEN" and tr.opened_at > review and eng.value(next(iter(eng.ledger.sleeves)))["exposure"] <= 10
    held = r.venue.positions()
    r.stop("test")

    r2 = runner(name, tmp_path, ex, clock)                      # a new process: the simulated account comes back from the records
    eng = begin(r2, script, end)
    assert r2.venue.positions() == held and held[sym] > 0 and eng.trades[tr.trade_id].status == "OPEN"
    drive(r2, clock, tr.original_deadline + timedelta(minutes=5))
    t = eng.trades[tr.trade_id]
    assert t.status == "CLOSED" and t.exit_reason in ("PLANNED_DEADLINE", "REVISED_DEADLINE")
    assert eng.store.one("SELECT COUNT(*) FROM fills")[0] == 2 and eng.store.one("SELECT COUNT(*) FROM extension_reviews")[0] == 1
    r2.stop("test")
    rep = r2.report()
    assert "MISMATCH" not in rep["reconciliations"] and rep["venue_order_states_observed"] == {} and rep["orders_sent_to_a_broker"] == 0
    assert {x["kind"] for x in eng.store.all("SELECT kind FROM forecasts WHERE book_id LIKE '%-book'")} == {"shadow issued"}
    nothing_left(ex)
    assert cli.run_audit(tmp_path / "shadow.sqlite") == 0
    with Reader(tmp_path / "shadow.sqlite", "shadow-" + name) as rd:
        assert rd.mode_label == "SHADOW, live prices, simulated orders" and mode_sentence(rd) == "Shadow run, no orders were sent."


def test_a_thousand_simulated_dollars(tmp_path):
    sym, px, review = CASES["binance"]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    r = runner("binance", tmp_path, ex, clock, run_id="shadow-binance-1000", budget_usd=D(1000))
    eng = begin(r, Script(px), review + timedelta(days=3))
    drive(r, clock, review + timedelta(minutes=3), step=60)
    assert next(iter(eng.trades.values())).status == "OPEN" and 10 < eng.value(next(iter(eng.ledger.sleeves)))["exposure"] <= 1000
    r.stop("test")
    assert "MISMATCH" not in r.report()["reconciliations"]
    nothing_left(ex)


def test_fill_price_fee_and_cash_by_hand(tmp_path):
    """Bid 59994, ask 60006. Slippage 2 bp: buy at 60006 * 1.0002 = 60018.0012, rounded up to 60018.01. Fee 0.1% of the bitcoin bought."""
    clock = SteppingClock(utc(2024, 4, 2, 12))
    ex = FakeExchange(clock, 60000)
    v = venue("binance", ex, clock)
    v.eligibility(["BTC/USDT"])
    q = v.quote("BTC/USDT")
    assert (q.bid, q.ask, q.ts, q.source) == (D(59994), D(60006), clock.now(), "binance book")
    v.submit(OrderRequest("a", "BTC/USDT", "BUY", D("0.00016"), price_bound=D(60300)))
    assert v.lookup("a").state == OrderState.ACKNOWLEDGED and not v.positions()          # the quote that led to the order never fills it
    clock.sleep(20)
    v.quote("BTC/USDT")
    f = v.lookup("a").fills[0]
    assert (f.price, f.fee, f.fee_asset, f.half_spread, f.slippage) == (D("60018.01"), D("0.00000016"), "BTC", D(6), D("12.01"))
    assert v.positions() == {"BTC/USDT": D("0.00015984")}
    with pytest.raises(BrokerReject, match="insufficient"):
        v.submit(OrderRequest("b", "BTC/USDT", "SELL", D("0.00016")))
    with pytest.raises(BrokerReject, match="minimum value"):
        v.submit(OrderRequest("c", "BTC/USDT", "BUY", D("0.00005")))
    with pytest.raises(BrokerReject, match="duplicate"):
        v.submit(OrderRequest("a", "BTC/USDT", "BUY", D("0.00016")))
    nothing_left(ex)


def test_no_fill_beyond_the_limit_after_the_window_or_in_a_closed_market():
    clock, px = SteppingClock(utc(2024, 4, 2, 15)), {"p": "1.08"}
    ex = FakeExchange(clock, lambda s, t: D(px["p"]))
    v = venue("oanda", ex, clock)
    v.eligibility(["EUR_USD"])
    req = dict(symbol="EUR_USD", side="BUY", qty=D(9))
    v.submit(OrderRequest("bound", **req, price_bound=D("1.0805")))
    px["p"] = "1.09"
    clock.sleep(20)
    v.quote("EUR_USD")
    assert v.open_orders() == ["bound"]
    v.cancel("bound")
    assert v.lookup("bound").state == OrderState.CANCELED
    v.submit(OrderRequest("late", **req, expires_at=clock.now() + timedelta(minutes=5)))
    clock.sleep(300)
    v.quote("EUR_USD")
    assert v.lookup("late").state == OrderState.EXPIRED
    v.submit(OrderRequest("weekend", **req))
    clock.t = utc(2024, 4, 6, 12)
    v.quote("EUR_USD")
    assert v.open_orders() == ["weekend"] and not v.positions()
    clock.t = utc(2024, 4, 7, 21, 1)
    old, v._source.quote = v._source.quote, lambda s: shadow.replace(old(s), ts=clock.now() - timedelta(minutes=10))
    v.quote("EUR_USD")
    assert not v.positions()                                    # a stale price fills nothing
    v._source.quote = old
    v.quote("EUR_USD")
    assert v.positions() == {"EUR_USD": D(9)}
    nothing_left(ex)


@pytest.mark.parametrize("name", CASES)
def test_the_connection_refuses_everything_that_is_not_a_read(name):
    sym, px, review = CASES[name]
    clock = SteppingClock(review)
    ex = FakeExchange(clock, px)
    v = venue(name, ex, clock)
    src = v._source
    sessions = {"alpaca": lambda: [src.api._session, src.data._session], "binance": lambda: [src.api.session, src.public.session], "oanda": lambda: [src.s]}[name]()
    host = {"alpaca": "paper-api.alpaca.markets", "binance": "data-api.binance.vision", "oanda": "api-fxpractice.oanda.com"}[name]
    for s in sessions:
        for m in ("POST", "PUT", "PATCH", "DELETE"):
            with pytest.raises(EndpointRefused, match="only read"):
                s.request(m, f"https://{host}/v2/orders")
        with pytest.raises(EndpointRefused):
            s.get("https://api.binance.com/api/v3/account")     # the host allowlist still applies
    src._rules = {}
    src.eligibility([sym])
    if name == "binance":
        src._symbol["x"] = sym
    with pytest.raises((EndpointRefused, BrokerReject)):        # even the adapter's own order method cannot get out
        src.submit(OrderRequest("x", sym, "BUY", src.rules(sym).min_qty, price_bound=D(px)))
    assert not ex.orders and {m for m, *_ in ex.requests} == {"GET"}


def test_shadow_never_uses_paper_or_live_keys(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for k in ("ALPACA_PAPER_KEY_ID", "ALPACA_PAPER_SECRET_KEY", "ALPACA_LIVE_KEY_ID", "ALPACA_LIVE_SECRET_KEY", "OANDA_PRACTICE_TOKEN", "OANDA_PRACTICE_ACCOUNT_ID", "OANDA_LIVE_TOKEN"):
        monkeypatch.setenv(k, "PKSOMETHING")
    for name in ("alpaca", "oanda"):
        with pytest.raises(MissingCredentials, match="SHADOW"):
            connect_shadow(name, lambda: utc(2024, 4, 2))
    ex = FakeExchange(SteppingClock(utc(2024, 4, 2, 12)), 60000)
    v = connect_shadow("binance", ex.clock.now, transport=ex)
    v.eligibility(["BTC/USDT"])
    v.quote("BTC/USDT")
    assert {h for _, h, *_ in ex.requests} == {"data-api.binance.vision"}
    assert not any("apikey" in k.lower() or "authorization" in k.lower() for *_, head, _ in ex.requests for k in head)


def test_records_are_separate_from_paper(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    begin(r, Script(px), review)
    with pytest.raises(LeaseHeld):
        runner("alpaca", tmp_path, ex, clock).start(review)     # one writer for one shadow run
    r.stop("test")
    assert not (tmp_path / "paper.sqlite").exists() and not (tmp_path / "data").exists()
    with pytest.raises(ModeMismatch):
        Store(tmp_path / "shadow.sqlite", "paper")
    paper = connect("alpaca", Settings(_env_file=None, alpaca_paper_key_id="PKTEST", alpaca_paper_secret_key="secret"), transport=ex)
    with pytest.raises(TypeError, match="simulated account"):
        ShadowRunner(paper, tmp_path)                           # a venue that can take orders is refused


def test_a_crash_with_a_waiting_entry_does_not_fill_it_after_its_window(tmp_path):
    sym, px, review = CASES["binance"]
    clock = SteppingClock(review - timedelta(minutes=2))
    ex = FakeExchange(clock, px)
    r = runner("binance", tmp_path, ex, clock)
    eng = begin(r, Script(px), review + timedelta(days=1))
    while not eng.om.orders:                                    # stop right after the decision, before any later quote
        r.cycle()
        clock.sleep(20)
    r.lease.release()                                           # the process dies: no stop(), no cancel
    clock.t = review + timedelta(hours=2)
    r2 = runner("binance", tmp_path, ex, clock)
    eng = begin(r2, Script(px), review + timedelta(days=1))
    assert len(r2.venue.open_orders()) == 1
    r2.cycle()
    assert not r2.venue.open_orders() and not r2.venue.positions() and not eng.om.orders
    assert next(iter(eng.trades.values())).status == "CANCELED"
    assert eng.ledger.reserved(next(iter(eng.ledger.sleeves))) == 0
    r2.stop("test")


def test_stop_is_watched_at_live_prices(tmp_path):
    sym, px, review = CASES["binance"]
    clock, now = SteppingClock(review - timedelta(minutes=2)), {"p": px}
    ex = FakeExchange(clock, lambda s, t: D(now["p"]))
    r = runner("binance", tmp_path, ex, clock)
    eng = begin(r, Script(px), review + timedelta(days=2))
    drive(r, clock, review + timedelta(minutes=2), step=20)
    now["p"] = 58000                                            # the scripted stop is 2% below 60000
    drive(r, clock, clock.now() + timedelta(minutes=1), step=20)
    t = next(iter(eng.trades.values()))
    assert (t.status, t.exit_reason) == ("CLOSED", "PROTECTIVE_STOP")
    sold = eng.store.one("SELECT price FROM fills ORDER BY known_at DESC")
    assert D(sold["price"]) < D(58000)                          # the fill is the market after the trigger, not the trigger price
    r.stop("test")
    nothing_left(ex)


def test_currency_financing_is_booked_once_across_a_restart(tmp_path):
    """9 or fewer euros held over Tuesday's 17:00 New York close: qty * 1.08 * -2% / 365, one day."""
    sym, px, review = CASES["oanda"]
    clock = SteppingClock(review - timedelta(minutes=2))
    ex = FakeExchange(clock, px)
    r, script = runner("oanda", tmp_path, ex, clock), Script(px)
    eng = begin(r, script, review + timedelta(days=3))
    drive(r, clock, review + timedelta(minutes=2), step=20)
    qty = r.venue.positions()[sym]
    r.stop("test")
    clock.t = utc(2024, 4, 2, 21, 30)                           # the close passed while nothing ran
    for _ in range(2):
        r = runner("oanda", tmp_path, ex, clock)
        eng = begin(r, script, review + timedelta(days=3))
        drive(r, clock, clock.now() + timedelta(minutes=5), step=60)
        r.stop("test")
    rows = eng.store.all("SELECT payload, known_at FROM journal WHERE event_type='FINANCING'")
    want = (qty * D("1.08") * D("-0.02") / 365).quantize(D("0.0001"))
    assert [(D(json.loads(x["payload"])["usd"]), x["known_at"]) for x in rows] == [(want, "2024-04-02T21:00:00Z")] and want < 0
    assert next(iter(eng.trades.values())).financing_usd == want
    # Wednesday's close counts three days, and yen are converted to dollars
    v = venue("oanda", FakeExchange(clock, 150), clock)
    v.eligibility(["USD_JPY"])
    v.restore([], [(utc(2024, 4, 3, 12), "USD_JPY", D(1000))])
    clock.t = utc(2024, 4, 3, 21, 1)
    v.quote("USD_JPY")
    assert [a.amount_usd for a in v.cash_activities(utc(2024, 4, 3, 12))] == [(D(1000) * D("-0.02") * 3 / 365).quantize(D("0.0001"))]


def test_dividend_and_split_follow_the_shares_held(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=2))
    price = {"p": D(500)}
    ex = FakeExchange(clock, lambda s, t: price["p"])
    ex.corporate = {"cash_dividends": [{"ex_date": "2024-04-03", "rate": 10, "payable_date": "2024-04-30"}], "forward_splits": [{"ex_date": "2024-04-04", "new_rate": 2, "old_rate": 1}]}
    r = runner("alpaca", tmp_path, ex, clock)
    eng = begin(r, Script(px), review + timedelta(days=5))
    drive(r, clock, review + timedelta(minutes=2), step=20)
    t = next(iter(eng.trades.values()))
    qty = r.venue.positions()[sym]
    t.active_deadline += timedelta(days=5)                      # keep it open past both dates
    clock.t = utc(2024, 4, 3, 13, 31)
    drive(r, clock, clock.now() + timedelta(minutes=2), step=60)
    assert t.dividends_usd == (qty * 10).quantize(D("0.01")) > 0
    clock.t, price["p"] = utc(2024, 4, 4, 13, 31), D(250)
    drive(r, clock, clock.now() + timedelta(minutes=2), step=60)
    assert r.venue.positions()[sym] == 2 * qty == eng.ledger.lots[t.trade_id].qty
    r.stop("test")
    assert not eng.store.one("SELECT COUNT(*) FROM reconciliations WHERE status='MISMATCH'")[0]
    nothing_left(ex)


def test_command_line(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for k in ("OANDA_SHADOW_TOKEN", "ALPACA_SHADOW_KEY_ID"):
        monkeypatch.delenv(k, raising=False)
    home = ["--home", str(tmp_path / "home")]
    for name in ("alpaca", "oanda"):
        assert cli.main([*home, "shadow", name]) == 2 and "UNVERIFIED" in capsys.readouterr().out
    doc = json.loads(next((tmp_path / "home" / "verification").glob("oanda-shadow-*.json")).read_text())
    assert (doc["status"], doc["mode"]) == ("UNVERIFIED", "shadow")
    with pytest.raises(SystemExit, match="does not offer"):
        cli.main([*home, "shadow", "binance", "--symbols", "SPY"])
    clock = SteppingClock(utc(2024, 4, 2, 12))
    ex = FakeExchange(clock, 60000)
    monkeypatch.setattr(shadow, "connect_shadow", lambda name, now, **k: connect_shadow(name, clock.now, transport=ex))
    monkeypatch.setattr("horizonlab.clock.SystemClock.now", lambda self: clock.now())
    monkeypatch.setattr("time.sleep", clock.sleep)
    assert cli.main([*home, "shadow", "binance", "--symbols", "BTC/USDT", "--check"]) == 0
    monkeypatch.setitem(__import__("horizonlab.adapters.paper", fromlist=["x"]).HISTORY_DAYS, "binance", 20)
    assert cli.main([*home, "shadow", "binance", "--symbols", "BTC/USDT", "--minutes", "2"]) == 0
    assert "No order was sent" in capsys.readouterr().out
    assert cli.main([*home, "reset-drawdown", "binance", "BTCUSDT", "--shadow", "--operator", "owner", "--why", "test"]) == 0
    assert "no drawdown halt" in capsys.readouterr().out
    c = open_readonly(tmp_path / "home" / "shadow.sqlite")
    assert c.execute("SELECT mode, label FROM runs").fetchall()[0][:] == ("shadow", "Shadow: live binance prices, $10 per instrument")
    assert parse_iso(c.execute("SELECT MAX(known_at) FROM snapshots").fetchone()[0]) == clock.now()
    nothing_left(ex)


def test_shadow_code_never_calls_an_order_method_of_the_source():
    """Structural guard: the only things asked of the real adapter are reads."""
    tree = ast.parse(Path(shadow.__file__).read_text())
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute) and n.value.attr == "_source"}
    assert used == {"eligibility", "_rules", "bars", "corporate_actions", "quote"}



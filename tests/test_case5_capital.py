"""Acceptance case 5: admission races, ownership, dust, fee assets, FX conversion, price growth above the limit, halts."""
import threading
from dataclasses import replace
from decimal import Decimal

import pytest
from helpers import D, NO_COST, broker_factory, cash_of, doc, fc, flat_bars, run_spec, spec

from horizonlab.audit import audit
from horizonlab.config import CostConfig, Mode, ProfileName, RunConfig
from horizonlab.costs import offline_rules
from horizonlab.db import Store
from horizonlab.engine import make_sleeves, register_run
from horizonlab.ledger import InsufficientCapital, Ledger
from horizonlab.models import BrokerEvent, Order, OrderState, Trade
from horizonlab.util import utc

T = utc(2024, 3, 5, 20, 30)
SPY, REAL = "SPY", {}


def ledger(tmp_path, symbols=("SPY",), mult="1", profile=ProfileName.PER_INSTRUMENT, rates=None):
    cfg = RunConfig(label="t", mode=Mode.OFFLINE, symbols=symbols, multiplier=Decimal(mult), profile=profile)
    st = Store(tmp_path / "l.sqlite", "offline")
    register_run(st, cfg, "r", T)
    table = {"USD": (D(1), "identity"), "USDT": (D(1), "test")} | (rates or {})
    return st, (lambda s=st: Ledger(s, "r", lambda a: table[a]))


def order(n: int, sleeve="SPY", symbol="SPY", side="BUY", qty="0.06", purpose="entry", trade=None, cat="SHORT") -> Order:
    t = trade or f"r:T{n}"
    return Order(f"r:O{n}", f"c{n}", "r", sleeve, t, symbol, cat, purpose, side, D(qty), "MARKET", OrderState.INTENT, T, [(t, D(qty))])


def trade(tid: str, symbol="SPY", sleeve="SPY", cat="SHORT", direction=1) -> Trade:
    return Trade(tid, "r", sleeve, symbol, cat, "s", "v", direction, "PLANNED", "d", T, "", "", "", D(1), T, "", 1)


@pytest.mark.parametrize("mult,amount", [("1", "6"), ("100", "600")])
def test_two_simultaneous_entries_cannot_both_fit(tmp_path, mult, amount):
    st, make = ledger(tmp_path, mult=mult)
    start, results = threading.Barrier(2), []

    def attempt(n: int) -> None:
        s = Store(tmp_path / "l.sqlite", "offline")
        led = make(s)
        start.wait()
        try:
            led.admit(order(n), D(amount), D(amount), lambda *_: D(0), D(0), T, {})
            results.append("ok")
        except InsufficientCapital as e:
            results.append(e.code)
        finally:
            s.close()
    ts = [threading.Thread(target=attempt, args=(i,)) for i in (1, 2)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert sorted(results) == ["EXPOSURE_CAP", "ok"]
    assert sum(D(r[0]) for r in st.all("SELECT exposure_usd FROM reservations WHERE status='active'")) == D(amount)
    assert st.one("SELECT COUNT(*) FROM orders")[0] == 1            # the loser left no intent behind
    st.close()


def test_reserved_cash_is_counted_once(tmp_path):
    st, make = ledger(tmp_path)
    led = make()
    led.admit(order(1), D(6), D(6), lambda *_: D(0), D(0), T, {})
    settled, reserved, exposure = led.available("SPY")
    assert (settled, reserved, exposure) == (10, 6, 6)              # total cash is still 10; 4 is free
    assert led.reconcile(T) == []
    st.close()


def test_daily_and_yearly_plans_share_one_ticker_without_cross_selling():
    bars = flat_bars("SPY", "2024-04-01T18:30:00Z", "2024-04-03T20:00:00Z", 100, {"2024-04-02T15:00:00Z": 101})
    at = "2024-04-01T19:30:00Z"
    st, eng = run_spec(spec("SPY", bars, [dict(at=at, category="SHORT", qty="0.03", stop_distance="30"), dict(at=at, category="LONG", qty="0.05", stop_distance="30")],
                            start="2024-04-01T18:30:00Z", end="2024-04-03T20:00:00Z",
                            forecasts=[fc("SPY", "SESSION_1", at, "2024-04-02T19:30:00Z"), fc("SPY", "YEAR_1", at, "2025-04-01T19:30:00Z")]))
    by = {t.category: t for t in eng.trades.values()}
    assert by["SHORT"].status == "CLOSED" and by["LONG"].status == "OPEN"
    assert eng.ledger.lots[by["SHORT"].trade_id].qty == 0 and eng.ledger.lots[by["LONG"].trade_id].qty == D("0.05")
    assert eng.broker.positions() == {"SPY": D("0.05")}
    sells = [r for r in st.all("SELECT * FROM fills WHERE side='SELL'")]
    assert len(sells) == 1 and D(sells[0]["qty"]) == D("0.03")
    # attribution by horizon plus unallocated cash equals total equity
    v = eng.value("SPY")
    assert 10 + sum(eng.trade_net(t.trade_id)[0] for t in by.values()) == v["equity"] == D("10.08")
    st.close()


def test_opposite_plans_in_one_market_are_refused():
    bars = flat_bars("EUR_USD", "2024-04-01T00:00:00Z", "2024-04-02T22:00:00Z", "1.1")
    at = "2024-04-01T20:30:00Z"
    st, eng = run_spec(spec("EUR_USD", bars, [dict(at=at, category="SHORT", qty="3", stop_distance="0.1"), dict(at=at, category="MID", qty="3", stop_distance="0.1", direction=-1)],
                            start="2024-04-01T00:00:00Z", end="2024-04-02T15:00:00Z", rules=dict(NO_COST, margin_rate="0.05"),
                            forecasts=[fc("EUR_USD", "SESSION_1", at, "2024-04-02T20:30:00Z"), fc("EUR_USD", "MONTH_1", at, "2024-05-01T20:30:00Z", "-0.05")]))
    codes = [r[0] for r in st.all("SELECT reason_code FROM decisions WHERE category='MID'")]
    opened = [t.category for t in eng.trades.values()]
    assert opened == ["SHORT"] and codes == ["CONFLICTING_DIRECTION"]
    st.close()


def _partial(symbol, sleeve, start, at, end, price, qty, matures):
    return run_spec(spec(symbol, flat_bars(symbol, start, end, price), [dict(at=at, category="LONG", qty=qty, stop_distance=str(D(price) / 5))], start=start, end=end, rules=NO_COST,
                         forecasts=[fc(symbol, "YEAR_1", at, matures)]), broker_factory=broker_factory(costs=CostConfig(partial_fill_every=1)))


def test_partial_fill_books_each_part_and_keeps_the_rest_reserved():
    st, eng = _partial("BTC/USDT", "BTCUSDT", "2024-04-01T18:30:00Z", "2024-04-01T23:30:00Z", "2024-04-03T20:00:00Z", 60000, "0.00012", "2025-04-01T23:30:00Z")
    assert [D(x["qty"]) for x in st.all("SELECT * FROM fills ORDER BY known_at")] == [D("0.00006"), D("0.00006")]
    rel = [doc(r, "payload") for r in st.all("SELECT payload FROM journal WHERE event_type='RELEASE' ORDER BY seq")]
    full = doc(st.one("SELECT payload FROM journal WHERE event_type='RESERVE'"), "payload")
    assert D(rel[0]["exposure_left"]) == D(full["new_exposure_usd"]) / 2 and D(rel[-1]["exposure_left"]) == 0
    assert cash_of(eng) == 10 - D("7.2")
    states = [r[0] for r in st.all("SELECT e.state FROM order_events e JOIN orders o USING(order_id) WHERE o.purpose='entry' ORDER BY e.seq")]
    assert states == ["INTENT", "SUBMITTED", "ACKNOWLEDGED", "PARTIALLY_FILLED", "FILLED"]
    st.close()


def test_unfilled_part_is_cancelled_when_the_entry_window_closes():
    """The exchange closes before the second half can fill. The filled half is kept, the rest is cancelled and its funds released."""
    st, eng = _partial("SPY", "SPY", "2024-04-01T18:30:00Z", "2024-04-01T19:30:00Z", "2024-04-03T20:00:00Z", 100, "0.08", "2025-04-01T19:30:00Z")
    t = eng.trades["r:T0001"]
    assert t.status == "OPEN" and t.entry_qty == D("0.04") and cash_of(eng) == 6
    states = [r[0] for r in st.all("SELECT e.state FROM order_events e JOIN orders o USING(order_id) WHERE o.purpose='entry' ORDER BY e.seq")]
    assert states[-3:] == ["PARTIALLY_FILLED", "CANCEL_REQUESTED", "CANCELED"]
    assert st.one("SELECT COUNT(*) FROM reservations WHERE status='active'")[0] == 0
    assert sum(o.remaining for o in eng.om.for_trade(t.trade_id, "protect")) == D("0.04")      # the stop covers exactly what is owned
    st.close()


def test_dust_is_shown_valued_and_later_swept_by_its_own_allocation():
    """A buy fee taken in BTC leaves a remainder below the venue step. It stays visible and is never called cash."""
    bars = flat_bars("BTC/USDT", "2024-03-05T00:00:00Z", "2024-03-12T00:00:00Z", 60000)
    e = [dict(at=f"2024-03-{d:02d}T23:30:00Z", category="SHORT", qty="0.00015", stop_distance="5000") for d in (5, 7)]
    f = [fc("BTC/USDT", "SESSION_1", x["at"], x["at"].replace(f"-{d:02d}T", f"-{d + 1:02d}T")) for x, d in zip(e, (5, 7))]
    st, eng = run_spec(spec("BTC/USDT", bars, e, start="2024-03-05T00:00:00Z", end="2024-03-10T00:00:00Z", rules={}, forecasts=f))
    a, b = eng.trades["r:T0001"], eng.trades["r:T0002"]
    assert a.status == b.status == "CLOSED"
    # 0.00015 bought, 0.00000015 paid as fee, 0.00014 sold, 0.00000985 left over from the first trade
    q = {r["trade_id"]: [D(x[0]) for x in st.all("SELECT qty FROM qty_entries WHERE trade_id=? ORDER BY entry_id", (r["trade_id"],))] for r in st.all("SELECT trade_id FROM trades")}
    assert q["r:T0001"][:3] == [D("0.00015"), D("-0.00000015"), D("-0.00014")]
    snap = st.one("SELECT * FROM snapshots WHERE sleeve_id='BTCUSDT' AND known_at='2024-03-07T00:00:00Z'")
    assert D(snap["residual_usd"]) == D("0.00000985") * 60000 and D(snap["residual_usd"]) > 0
    assert D(snap["equity_usd"]) == D(snap["cash_usd"]) + D(snap["inventory_usd"])
    swept = [r["event"] for r in st.all("SELECT event FROM trade_events WHERE trade_id='r:T0001'")]
    left = sum(l.qty for l in eng.ledger.lots.values())
    assert eng.broker.positions().get("BTC/USDT", D(0)) == left
    assert ("RESIDUAL_SWEPT" in swept) == (len(q["r:T0001"]) > 3)
    assert {r[0] for r in st.all("SELECT status FROM reconciliations")} == {"OK"}
    st.close()


def test_two_working_stops_never_claim_the_same_dust():
    """Regression: a remainder of a closed trade was promised to the stops of two open trades and sold twice."""
    fee = {"half_spread_bps": "0", "slippage_bps": "0", "fee_schedule": "flat", "fee_asset": "received", "fee_fixed": "0", "fee_rate": "0.08", "min_notional": "1"}
    bars = flat_bars("BTC/USDT", "2024-02-26T00:00:00Z", "2024-03-08T00:00:00Z", 60000, {"2024-03-05T12:00:00Z": 40000})
    e = [dict(at="2024-02-26T23:30:00Z", category="SHORT", qty="0.00005", stop_distance="30000"),
         dict(at="2024-03-01T23:30:00Z", category="MID", qty="0.00005", stop_distance="10000"), dict(at="2024-03-01T23:30:00Z", category="LONG", qty="0.00005", stop_distance="12000")]
    f = [fc("BTC/USDT", h, x["at"], m, "0.9") for x, h, m in zip(e, ("SESSION_1", "MONTH_1", "YEAR_1"), ("2024-02-27T23:30:00Z", "2024-04-01T23:30:00Z", "2025-03-01T23:30:00Z"))]
    st, eng = run_spec(spec("BTC/USDT", bars, e, start="2024-02-26T00:00:00Z", end="2024-03-07T00:00:00Z", rules=fee, forecasts=f))
    assert [t.status for t in eng.trades.values()] == ["CLOSED"] * 3
    # each 0.00005 purchase pays 0.000004 in BTC. The first trade sells 0.00004 and leaves 0.000006. The first stop needs 0.000004 of it, 0.000002 remain.
    assert {k[-1]: v.qty for k, v in eng.ledger.lots.items()} == {"1": D("0.000002"), "2": D(0), "3": D("0.000006")}
    assert not [p for k in audit(st.conn, "r") for p in k.problems or []]
    st.close()


def test_a_position_too_small_to_sell_becomes_overdue_and_is_sold_when_possible():
    """Half of the entry fills, the rest leaves the price bound and is cancelled. The $3 left is under the $5 venue minimum when it is due."""
    bars = flat_bars("BTC/USDT", "2024-03-01T00:00:00Z", "2024-03-12T00:00:00Z", 60000, {"2024-03-03T00:00:00Z": 61000, "2024-03-06T12:00:00Z": 110000})
    e = [dict(at="2024-03-02T23:30:00Z", category="SHORT", qty="0.0001", stop_distance="9000")]
    st, eng = run_spec(spec("BTC/USDT", bars, e, start="2024-03-01T00:00:00Z", end="2024-03-09T00:00:00Z", rules=dict(NO_COST),
                            forecasts=[fc("BTC/USDT", "SESSION_1", e[0]["at"], "2024-03-03T23:30:00Z")]), broker_factory=broker_factory(costs=CostConfig(partial_fill_every=1)))
    assert eng.trades["r:T0001"].entry_qty == D("0.00005")
    ev = [(r["event"], r["known_at"]) for r in st.all("SELECT event, known_at FROM trade_events ORDER BY seq") if r["event"] in ("DEADLINE_EXTENDED", "OVERDUE", "CLOSED")]
    assert ev == [("OVERDUE", "2024-03-04T00:00:01Z"), ("CLOSED", "2024-03-06T23:30:01Z")] and eng.trades["r:T0001"].extensions == 0
    why = doc(st.one("SELECT payload FROM trade_events WHERE event='OVERDUE'"), "payload")["why"]
    assert why == "the position is below the venue's minimum order"
    inc = [(r["kind"], r["status"]) for r in st.all("SELECT kind, status FROM incidents ORDER BY seq")]
    assert ("EXIT_OVERDUE", "OPEN") in inc and inc[-2:] == [("EXIT_OVERDUE", "RESOLVED"), ("UNSELLABLE_POSITION", "RESOLVED")]
    assert not [p for k in audit(st.conn, "r") for p in k.problems or []]
    st.close()


def test_a_third_asset_fee_is_bought_not_borrowed(tmp_path):
    st, make = ledger(tmp_path, ("BTC/USDT",), rates={"BNB": (D(600), "test rate")})
    led, r = make(), replace(offline_rules("BTC/USDT"), fee_asset="BNB")
    t = trade("r:T1", "BTC/USDT", "BTCUSDT")
    o = order(1, "BTCUSDT", "BTC/USDT", qty="0.0001")
    led.save_order(o, T), led.save_trade(t, T)
    led.post_fill(o, BrokerEvent("FILL", "c1", T, "b1", "e1", D("0.0001"), D(60000), D("0.00001"), "BNB"), {"r:T1": t}, r, None)
    assert led.bal[("BTCUSDT", "BNB")][0] == 0 and t.fees_usd == D("0.006")
    assert led.bal[("BTCUSDT", "USDT")][0] == D("3.994")            # 10 - 6 principal - 0.006 fee
    assert led.lots["r:T1"].qty == D("0.0001") and led.reconcile(T) == []
    st.close()


def test_usd_and_usdt_are_separate_balances_with_a_recorded_conversion(tmp_path):
    st, make = ledger(tmp_path, ("BTC/USDT", "SPY"))
    led = make()
    assert led.bal[("BTCUSDT", "USDT")][0] == 10 and led.bal[("BTCUSDT", "USD")][0] == 0 and led.bal[("SPY", "USD")][0] == 10
    c = doc(st.one("SELECT payload FROM journal WHERE event_type='CONVERSION'"), "payload")
    assert c["usd_per_usdt"] == "1" and c["cost_usd"] == "0" and "assumption" in c["source"]
    st.close()


def test_yen_profit_is_converted_at_the_recorded_rate(tmp_path):
    st, make = ledger(tmp_path, ("USD_JPY",), rates={"JPY": (D(1) / D("151.5"), "USD_JPY mid 151.5")})
    led, r = make(), offline_rules("USD_JPY")
    t = trade("r:T1", "USD_JPY", "USDJPY")
    led.save_trade(t, T)
    for n, (side, px, why) in enumerate((("BUY", 150, "entry"), ("SELL", "151.5", "exit")), 1):
        o = order(n, "USDJPY", "USD_JPY", side, "9", why, "r:T1")
        led.save_order(o, T)
        led.post_fill(o, BrokerEvent("FILL", f"c{n}", T, None, f"e{n}", D(9), D(px)), {"r:T1": t}, r, None)
    # 9 units x 1.5 yen = 13.5 yen = 0.0891 dollars at 151.5, at the venue's four decimals
    assert led.bal[("USDJPY", "USD")][0] == D("10.0891") and led.lots["r:T1"].qty == 0
    x = doc(st.one("SELECT payload FROM journal WHERE event_type='FX_CONVERSION'"), "payload")
    assert x["pnl_quote"] == "13.5" and "151.5" in x["source"]
    st.close()


def _growth(path, entries=(), end="2024-04-04T20:00:00Z", **cfg):
    bars = flat_bars("SPY", "2024-04-01T18:30:00Z", end, 100, path)
    e = [dict(at="2024-04-01T19:30:00Z", category="LONG", qty="0.098", stop_distance="80"), *entries]
    return run_spec(spec("SPY", bars, e, start="2024-04-01T18:30:00Z", end=end, risk={"slippage_bound_bps": "0"},
                         forecasts=[fc("SPY", "YEAR_1", "2024-04-01T19:30:00Z", "2025-04-01T19:30:00Z"), fc("SPY", "SESSION_1", "2024-04-02T19:30:00Z", "2024-04-03T19:30:00Z")]), **cfg)


def test_growth_above_the_limit_blocks_increases_but_never_forces_a_sale():
    st, eng = _growth({"2024-04-02T15:00:00Z": "104.08163266"}, [dict(at="2024-04-02T19:30:00Z", category="SHORT", qty="0.001", stop_distance="50")])
    t = eng.trades["r:T0001"]
    assert t.status == "OPEN" and t.entry_value_quote == D("9.8") and len(eng.trades) == 1
    assert eng.value("SPY")["exposure"] == pytest.approx(D("10.2"), abs=D("1e-6"))
    snap = doc(st.one("SELECT detail FROM snapshots WHERE sleeve_id='SPY' ORDER BY snapshot_id DESC"))
    assert D(snap["excess_usd"]) == pytest.approx(D("0.2"), abs=D("1e-6"))
    assert st.one("SELECT COUNT(*) FROM incidents WHERE kind='EXPOSURE_ABOVE_LIMIT' AND status='OPEN'")[0] == 1
    assert st.one("SELECT reason_code FROM decisions WHERE category='SHORT' AND scheduled_for='2024-04-02T19:30:00Z'")[0] in ("CAPITAL_OCCUPIED", "BELOW_VENUE_MINIMUM")
    st.close()


def test_drawdown_is_measured_from_the_high_not_from_ten_dollars():
    # equity peaks at 0.2 + 0.098 * 120 = 11.96; 15% below is 10.166, still above the initial ten dollars
    st, eng = _growth({"2024-04-02T15:00:00Z": 120, "2024-04-03T15:00:00Z": 114, "2024-04-04T15:00:00Z": "101.6"})
    e = doc(st.one("SELECT payload FROM journal WHERE event_type='DRAWDOWN_HALT' AND sleeve_id='SPY'"), "payload")
    assert D(e["high_water"]) == D("11.96") and D(e["equity"]) == D("10.1568") > 10
    assert eng.halted("SPY") == "DRAWDOWN_HALT" and eng.trades["r:T0001"].status == "OPEN"
    st.close()


def test_scaled_profile_scales_equity_and_limit_together():
    cfg = RunConfig(label="t", mode=Mode.OFFLINE, symbols=("SPY", "BTC/USDT"), multiplier=D(100))
    assert [(s.initial_usd, s.cap_usd) for s in make_sleeves(cfg)] == [(1000, 1000), (1000, 1000)]
    three = RunConfig(label="t", mode=Mode.OFFLINE, symbols=("SPY", "BTC/USDT", "ETH/USDT", "EUR_USD"), profile=ProfileName.THREE_MARKETS)
    assert [(s.sleeve_id, s.symbols, s.initial_usd) for s in make_sleeves(three)] == [
        ("EQUITY", ("SPY",), 10), ("CRYPTO", ("BTC/USDT", "ETH/USDT"), 10), ("FX", ("EUR_USD",), 10)]


def test_external_activity_is_reviewed_and_never_adopted_or_cancelled():
    sink = []
    bars = flat_bars("SPY", "2024-04-01T18:30:00Z", "2024-04-03T20:00:00Z", 100)
    at = "2024-04-01T19:30:00Z"

    def make(*a):
        b = broker_factory(sink=sink)(*a)
        b.foreign = [BrokerEvent("FILL", "someone-elses-order", T, "x1", "x-exec", D(1), D(100), D(0), "USD")]
        b._pos["SPY"] = D(1)                # a position that existed before the bot started
        return b
    st, eng = run_spec(spec("SPY", bars, [dict(at=at, category="LONG", qty="0.05", stop_distance="30")], start="2024-04-01T18:30:00Z", end="2024-04-03T20:00:00Z",
                            forecasts=[fc("SPY", "YEAR_1", at, "2025-04-02T19:30:00Z")]), broker_factory=make)
    assert eng.trades == {} and eng.ledger.lots == {} and sink[0].cancels == [] and sink[0].submitted == []
    assert cash_of(eng) == 10 and eng.blocked
    assert st.one("SELECT reason_code FROM decisions WHERE category='LONG' AND scheduled_for=?", (at,))[0] == "RECONCILIATION_REVIEW"
    kinds = {r[0] for r in st.all("SELECT kind FROM incidents WHERE status='OPEN'")}
    assert {"UNKNOWN_ACTIVITY", "RECONCILIATION_MISMATCH"} <= kinds
    st.close()


def test_journal_and_fills_are_append_only(tmp_path):
    import sqlite3
    st, make = ledger(tmp_path)
    for t in ("journal", "cash_entries", "decisions", "fills", "forecasts", "forecast_scores", "snapshots"):
        if st.one(f"SELECT 1 FROM {t}"):
            with pytest.raises(sqlite3.IntegrityError, match="append only"):
                st.conn.execute(f"DELETE FROM {t}")
    with pytest.raises(sqlite3.IntegrityError, match="append only"):
        st.conn.execute("UPDATE cash_entries SET amount='999'")
    st.close()

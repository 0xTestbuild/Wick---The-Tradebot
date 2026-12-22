"""Costs are charged once, venue rounding, regulatory fees, dividends, splits, delisting and FX financing."""
from decimal import Decimal

import pytest
from helpers import D, NO_COST, cash_of, doc, fc, flat_bars, run_spec, spec

from horizonlab.config import CostConfig
from horizonlab.costs import apply_cost_config, compute_fee, exit_estimate, executable, offline_rules, sellable
from horizonlab.market import CorporateAction
from horizonlab.models import Quote
from horizonlab.util import utc

T = utc(2024, 6, 3, 15)
AT = "2024-04-01T19:30:00Z"
START, END = "2024-04-01T18:30:00Z", "2024-04-04T20:00:00Z"


def q(sym, mid, r):
    h = D(mid) * r.half_spread_bps / 10000
    return Quote(sym, T, D(mid) - h, D(mid) + h, D(mid), "t")


def test_spread_and_slippage_are_inside_the_price_and_fees_are_separate():
    r = offline_rules("BTC/USDT")
    x = q("BTC/USDT", 60000, r)
    px = executable(r, x, "SELL")
    assert px == D("59985.00")                                # 60000 - 3 half spread - 2 bps slippage (11.9994), rounded down to the tick
    e = exit_estimate(r, x, D("0.0001"), 1, T)
    assert e.gross_quote == D("5.998500") and e.fee_quote == D("0.0059985") and e.net_quote == e.gross_quote - e.fee_quote


def test_regulatory_fee_rounds_up_to_a_cent_on_sells_only():
    r = offline_rules("SPY")
    assert compute_fee(r, "BUY", D("0.1"), D(500), T).amount == 0
    assert compute_fee(r, "SELL", D("0.018"), D(500), T).amount == D("0.01")
    assert compute_fee(r, "SELL", D(100), D(500), T).amount == D("1.41")      # 50,000 x 0.0000278 + 100 x 0.000166 = 1.4066


def test_unsellable_quantity():
    r = offline_rules("BTC/USDT")
    assert sellable(r, D("0.000099"), D(60000)) == D("0.00009")
    assert sellable(r, D("0.00008"), D(60000)) == 0            # 4.80 is below the 5 dollar minimum


def test_cost_multipliers():
    r = apply_cost_config(offline_rules("EUR_USD"), CostConfig(spread_mult=D(2), financing_mult=D(2)))
    assert r.half_spread_bps == D("1.4") and r.financing_long == D("-0.060") and r.financing_short == D("0.0025")


def _spy(path, actions, rules=None, category="LONG"):
    from horizonlab import scenarios
    from horizonlab.db import Store
    from horizonlab.market import InstrumentData
    from horizonlab.util import parse_iso
    sp = spec("SPY", flat_bars("SPY", START, END, 100, path), [dict(at=AT, category=category, qty="0.05", stop_distance="50")], start=START, end=END, rules=NO_COST | (rules or {}),
              forecasts=[fc("SPY", "YEAR_1", AT, "2025-04-01T19:30:00Z")])
    st = Store(":memory:", "offline")
    eng = scenarios.build(st, sp, "r")
    d = eng.data["SPY"]
    eng.data["SPY"] = eng.broker.data["SPY"] = InstrumentData("SPY", d.frame(), actions, source="t")
    eng.run(parse_iso(START), parse_iso(END)), eng.finish(parse_iso(END))
    return st, eng


def test_dividend_is_income_of_the_trade():
    st, eng = _spy({"2024-04-02T13:30:00Z": 99}, (CorporateAction("dividend", "2024-04-02", D(1), "2024-04-03"),))
    t = eng.trades["r:T0001"]
    assert t.dividends_usd == D("0.05") and eng.value("SPY")["equity"] == 10 == cash_of(eng) + D("0.05") * 99      # price drop and dividend cancel
    st.close()


def test_split_creates_no_profit_and_moves_the_stop():
    st, eng = _spy({"2024-04-02T13:30:00Z": 50}, (CorporateAction("split", "2024-04-02", D(2)),))
    t = eng.trades["r:T0001"]
    assert eng.ledger.lots[t.trade_id].qty == D("0.10") and eng.value("SPY")["equity"] == 10 and t.stop_price == 25 and t.status == "OPEN"
    assert sum(o.remaining for o in eng.om.for_trade(t.trade_id, "protect")) == D("0.10")
    assert {r[0] for r in st.all("SELECT status FROM reconciliations")} == {"OK"}
    st.close()


def test_delisting_pays_the_final_cash_and_closes_the_trade():
    st, eng = _spy({}, (CorporateAction("delist", "2024-04-03", D(80)),))
    t = eng.trades["r:T0001"]
    assert t.status == "CLOSED" and t.exit_reason == "DELISTED" and cash_of(eng) == D(9)
    st.close()


def test_fx_financing_is_charged_per_session_and_three_days_on_wednesday():
    at = "2024-04-01T20:30:00Z"
    st, eng = run_spec(spec("EUR_USD", flat_bars("EUR_USD", "2024-04-01T00:00:00Z", "2024-04-05T00:00:00Z", "1.1"), [dict(at=at, category="MID", qty="9", stop_distance="0.2")],
                            start="2024-04-01T00:00:00Z", end="2024-04-05T00:00:00Z", rules=NO_COST | {"financing_long": "-0.0365", "accounting_quantum": "0.00000001"},
                            forecasts=[fc("EUR_USD", "MONTH_1", at, "2024-05-01T20:30:00Z")]))
    days = [doc(r, "payload")["days"] for r in st.all("SELECT payload FROM journal WHERE event_type='FINANCING' ORDER BY seq")]
    assert days == [1, 1, 3, 1]                                # Monday, Tuesday, Wednesday (three days), Thursday
    assert eng.trades["r:T0001"].financing_usd == -D("9") * D("1.1") * D("0.0001") * 6
    st.close()


def test_edge_gate_compares_forecast_with_all_costs():
    f = dict(start="2024-04-01T18:30:00Z", end="2024-04-02T01:00:00Z")
    at = "2024-04-01T23:30:00Z"
    for pred, code in (("0.0031", "FIXTURE_ENTRY"), ("0.0029", "EDGE_BELOW_COST")):
        # round trip: 0.2% fees + 1 bp spread + 4 bps slippage = 25 bps, allowance 5 bps: more than 30 bps is needed
        st, _ = run_spec(spec("BTC/USDT", flat_bars("BTC/USDT", f["start"], f["end"], 60000), [dict(at=at, category="SHORT", qty="0.00015", stop_distance="5000")], **f, rules={},
                              forecasts=[fc("BTC/USDT", "SESSION_1", at, "2024-04-02T23:30:00Z", pred)]))
        assert st.one("SELECT reason_code FROM decisions WHERE scheduled_for=?", (at,))[0] == code
        st.close()


@pytest.mark.parametrize("bound,filled", [("0", False), ("50", True)])
def test_fill_outside_the_reserved_bound_is_refused(bound, filled):
    at = "2024-04-01T23:30:00Z"
    st, eng = run_spec(spec("BTC/USDT", flat_bars("BTC/USDT", "2024-04-01T18:30:00Z", "2024-04-02T06:00:00Z", 60000, {at: "60100"}),
                            [dict(at=at, category="SHORT", qty="0.00015", stop_distance="5000")], start="2024-04-01T18:30:00Z", end="2024-04-02T06:00:00Z", rules=NO_COST,
                            risk={"slippage_bound_bps": bound}, forecasts=[fc("BTC/USDT", "SESSION_1", at, "2024-04-02T23:30:00Z")]))
    assert (eng.trades["r:T0001"].status == "OPEN") is filled and cash_of(eng) == (10 - Decimal("0.00015") * 60100 if filled else 10)
    st.close()

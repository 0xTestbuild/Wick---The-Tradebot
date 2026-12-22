"""Acceptance cases 1 to 3: exact hand worked money, forecast scores, decisions and the counterfactual."""
import copy

import pytest
from helpers import EXPECTED, D, cash_of, doc, run_named, run_spec

from horizonlab import scenarios


def test_right_direction_losing_trade():
    x = EXPECTED["case1"]
    st, eng = run_named("case1_right_direction_losing_trade")
    tr = next(iter(eng.trades.values()))
    assert tr.status == "CLOSED" and tr.category == "SHORT" and tr.exit_reason == "THESIS_BROKEN"
    gross = tr.exit_value_quote - tr.entry_value_quote
    assert gross == D(x["gross"]) and tr.fees_usd == D(x["fees"])
    assert eng.trade_net(tr.trade_id)[0] == D(x["net"])
    assert cash_of(eng) == D(x["cash"]) and eng.value("SPY")["equity"] == D(x["cash"])
    assert eng.ledger.lots[tr.trade_id].qty == D(x["position"])
    s = {r["model"]: r for r in st.all("SELECT f.model, s.* FROM forecast_scores s JOIN forecasts f USING(forecast_id)")}
    assert D(s["ridge"]["actual_return"]) == D(x["actual_gain"]) and D(s["ridge"]["abs_error"]) == D(x["abs_error"])
    assert s["ridge"]["direction_correct"] == 1
    assert D(s["zero"]["abs_error"]) == D(x["baseline_abs_error"])
    # the forecast matured after the trade had closed, and it stayed anchored to its own origin
    f = st.one("SELECT * FROM forecasts WHERE model='ridge'")
    assert f["matures_at"] > st.one("SELECT known_at FROM trade_events WHERE event='CLOSED'")[0]
    assert D(f["reference_price"]) == D("101") or D(f["reference_price"]) == D("100")
    st.close()


def test_fee_loss_and_a_justified_extension():
    x = EXPECTED["case2"]
    st, eng = run_named("case3a_extension_succeeds")
    r = st.one("SELECT * FROM extension_reviews ORDER BY known_at")
    d = doc(r)
    assert r["outcome"] == "approved" and r["eligible"] == 1
    assert D(d["exit_now"]["lifetime_usd"]) == D(x["exit_now_lifetime"])
    assert 10 + D(d["exit_now"]["lifetime_usd"]) == D(x["exit_now_cash"])
    assert D(d["break_even_price"]) == D(x["break_even_bid"])
    assert D(d["hold"]["lifetime_usd"]) == D(x["hold_lifetime"])
    assert D(d["incremental_usd"]) == D(x["incremental"])
    assert D(d["uncertainty_usd"]) == D(x["uncertainty"])
    assert D(d["conservative_usd"]) == D(x["conservative"])
    assert D(d["hurdle_usd"]) == D(x["hurdle"])
    assert d["loss_kind"] == "fees erased a positive trade" and d["additional_capital_usd"] == "0"
    assert d["errors"]["count"] == 30 and d["direction_favorable_so_far"] is True
    st.close()


def test_same_evidence_two_futures():
    a, ea = run_named("case3a_extension_succeeds")
    b, eb = run_named("case3b_extension_fails")
    assert cash_of(ea) == D(EXPECTED["case3a"]["cash"]) and cash_of(eb) == D(EXPECTED["case3b"]["cash"])
    ra, rb = (s.one("SELECT * FROM extension_reviews ORDER BY known_at") for s in (a, b))
    assert ra["reason"] == rb["reason"] and ra["reason_code"] == rb["reason_code"]
    da, db = doc(ra), doc(rb)
    for d in (da, db):                      # identifiers contain the run name; everything else must match exactly
        d.pop("original_forecast_id"), d["hold"].pop("forecast_id")
    assert da == db
    oa, ob = (doc(s.one("SELECT * FROM extension_outcomes")) for s in (a, b))
    assert D(oa["extension_minus_exit_usd"]) == D(EXPECTED["case3a"]["vs_original_exit"])
    assert D(ob["extension_minus_exit_usd"]) == D(EXPECTED["case3b"]["vs_original_exit"])
    assert oa["alternative_is_hypothetical"] is True
    # exactly one extension each, size unchanged, no money added, no averaging down
    for eng in (ea, eb):
        t = next(iter(eng.trades.values()))
        assert t.extensions == 1 and t.entry_qty == t.exit_qty == D("0.1") and len(eng.trades) == 1
        assert t.original_deadline < t.active_deadline <= t.hard_limit
    a.close(), b.close()


def _denied(change) -> tuple[str, str, D]:
    sp = copy.deepcopy(scenarios.load_spec("case3a_extension_succeeds"))
    change(sp)
    st, eng = run_spec(sp)
    r = st.one("SELECT * FROM extension_reviews ORDER BY known_at")
    t = next(iter(eng.trades.values()))
    out = (r["outcome"] if r else None, r["reason_code"] if r else t.exit_reason, cash_of(eng), t, st.one("SELECT COUNT(*) FROM extension_reviews")[0])
    st.close()
    return out


def test_denied_when_uncertainty_is_eight_cents():
    x = EXPECTED["case3c"]
    st, eng = run_named("case3c_extension_denied")
    r = st.one("SELECT * FROM extension_reviews")
    d = doc(r)
    assert (r["outcome"], r["reason_code"]) == ("denied", "BELOW_HURDLE")
    assert D(d["uncertainty_usd"]) == D(x["uncertainty"]) and D(d["conservative_usd"]) == D(x["conservative"])
    assert cash_of(eng) == D(x["cash"]) and next(iter(eng.trades.values())).extensions == 0
    # the alternative that was not taken is still scored, as a hypothetical
    assert D(doc(st.one("SELECT * FROM extension_outcomes"))["extension_minus_exit_usd"]) == D("0.08")
    st.close()


def test_denied_with_inadequate_history():
    out, code, cash, t, _ = _denied(lambda s: s.update(errors=s["errors"][:29]))
    assert (out, code, t.extensions) == ("denied", "INADEQUATE_HISTORY", 0) and cash == D("9.98")


def test_blocked_when_the_thesis_is_broken_at_the_review():
    out, code, cash, t, _ = _denied(lambda s: s.update(thesis_broken_from={"at": "2024-03-06T20:30:00Z", "why": "The trend reversed."}))
    assert (out, code, t.extensions) == ("blocked", "THESIS_BROKEN", 0) and cash == D("9.98")


def test_blocked_when_the_quote_is_stale():
    def drop(s):
        s["bars"] = [b for b in s["bars"] if b[0] != "2024-03-06T20:00:00Z"]
    out, code, _, t, _ = _denied(drop)
    assert (out, code, t.extensions) == ("blocked", "STALE_QUOTE", 0)


def test_hard_stop_beats_the_extension():
    def stop(s):
        s["entries"][0]["stop_distance"] = "1"
        s["bars"] = [["2024-03-06T14:30:00Z", "90.05", "90.05", "88", "90.05"] if b[0] == "2024-03-06T14:30:00Z" else b for b in s["bars"]]
    out, code, cash, t, n = _denied(stop)
    assert t.exit_reason == "PROTECTIVE_STOP" and t.extensions == 0 and n == 0 and code == "PROTECTIVE_STOP"
    assert cash == 10 + (D("89") - D("90")) * D("0.1") - D("0.04")


def test_mandatory_flat_blocks_the_extension():
    from datetime import timedelta

    from horizonlab.util import parse_iso
    def flat(s):
        s["horizons"]["SHORT"]["intraday"] = True
        s["entries"][0]["at"] = "2024-03-06T15:30:00Z"
        s["bars"] = [b for b in s["bars"] if b[0] < "2024-03-06"] + [["2024-03-06T14:30:00Z", 90, 90, 90, 90], ["2024-03-06T15:00:00Z", 90, 90, 90, 90],
            ["2024-03-06T15:30:00Z", 90, 90, 90, 90], ["2024-03-06T20:00:00Z", 90.2, 90.2, 90.2, 90.2], ["2024-03-06T20:30:00Z", 90.2, 90.2, 90.2, 90.2]]
        s["forecasts"][0] |= {"issued_at": "2024-03-06T15:30:00Z", "matures_at": "2024-03-06T21:00:00Z"}
    out, code, cash, t, _ = _denied(flat)
    assert (out, code) == ("blocked", "MANDATORY_FLAT") and t.exit_reason == "MANDATORY_FLAT" and cash == D("9.98")
    assert t.mandatory_flat == t.hard_limit - timedelta(minutes=30) == parse_iso("2024-03-06T20:30:00Z")


def test_a_second_extension_is_refused():
    def still_losing(s):
        s["bars"] = [b if b[0] < "2024-03-07" else [b[0], "90.2", "90.2", "90.2", "90.2"] for b in s["bars"]]
    out, code, cash, t, n = _denied(still_losing)
    assert t.extensions == 1 and n == 2 and t.exit_reason == "REVISED_DEADLINE" and cash == D("9.98")


@pytest.mark.parametrize("name", list(scenarios.SCENARIOS))
def test_scenarios_reconcile_and_never_borrow(name):
    st, eng = run_named(name)
    assert {r[0] for r in st.all("SELECT status FROM reconciliations")} == {"OK"}
    assert all(D(r[0]) >= 0 for r in st.all("SELECT settled FROM balances"))
    st.close()

"""Acceptance case 6: lost replies, crashes, duplicate and late fills, migrations, restores and halts across restarts."""
import json
import sqlite3
from datetime import timedelta

import pytest
from helpers import D, NO_COST, FaultyBroker, broker_factory, cash_of, closes_at, doc, fc, flat_bars, opens_at, restart, spec

from horizonlab import scenarios
from horizonlab.config import CostConfig
from horizonlab.db import MIGRATIONS, ModeMismatch, Store, open_readonly
from horizonlab.models import BrokerEvent, OrderState
from horizonlab.util import iso, parse_iso

AT, NEXT, END = "2024-04-01T23:30:00Z", "2024-04-02T23:30:00Z", "2024-04-06T00:00:00Z"
START = "2024-04-01T18:00:00Z"


def setup(tmp_path, cat="SHORT", path=None, costs=None, stop="12000", cls=FaultyBroker):
    f = [fc("BTC/USDT", "SESSION_1", AT, NEXT), fc("BTC/USDT", "YEAR_1", AT, "2025-04-01T23:30:00Z")]
    sp = spec("BTC/USDT", flat_bars("BTC/USDT", START, END, 60000, path), [dict(at=AT, category=cat, qty="0.00012", stop_distance=stop)], start=START, end=END, rules=NO_COST | {"min_notional": "1"}, forecasts=f)
    sink = []
    st = Store(tmp_path / "offline.sqlite", "offline")
    eng = scenarios.build(st, sp, "r", broker_factory=broker_factory(cls, costs, sink))
    return st, eng, sink[0]


def step(eng, ts, opens=True):
    t = parse_iso(ts)
    eng.step(t, closes_at(eng, t), opens_at(eng, t) if opens else [])


def seq(eng, a, b):
    t = parse_iso(a) + timedelta(minutes=30)
    while t <= parse_iso(b):
        step(eng, iso(t))
        t += timedelta(minutes=30)


def states(st, purpose="entry"):
    return [r[0] for r in st.all("SELECT e.state FROM order_events e JOIN orders o USING(order_id) WHERE o.purpose=? ORDER BY e.seq", (purpose,))]


def test_accepted_order_with_a_lost_reply_is_not_sent_twice(tmp_path):
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-01T23:00:00Z")
    br.lose_reply, br.lookup_down = 1, True
    step(eng, AT, opens=False)
    o = next(iter(eng.om.orders.values()))
    assert o.state == OrderState.UNKNOWN and len(br.submitted) == 1
    assert st.one("SELECT COUNT(*) FROM reservations WHERE status='active'")[0] == 1          # money stays reserved while unknown
    assert eng.ledger.reserved("BTCUSDT") > 7
    for s, i in opens_at(eng, parse_iso(AT)):      # the process dies here; the venue fills the order at the bar open meanwhile
        br.on_open(s, i)
    e2 = restart(eng, parse_iso(AT))
    br.lookup_down = False
    e2.recover()
    t = e2.trades["r:T0001"]
    assert t.status == "OPEN" and t.entry_qty == D("0.00012") and len(br.submitted) >= 1
    entries = [c for c in br.submitted if c == o.client_order_id]
    assert len(entries) == 1 and st.one("SELECT COUNT(*) FROM fills")[0] == 1
    assert e2.ledger.reserved("BTCUSDT") == 0 and e2.ledger.reconcile(e2.now(), br.positions()) == []
    st.close()


def test_order_that_never_arrived_is_resent_once_with_the_same_identity(tmp_path):
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-01T23:00:00Z")
    br.lose_request = 1
    step(eng, AT)
    o = next(iter(eng.om.orders.values()))
    assert o.state == OrderState.UNKNOWN and br.submitted == []
    step(eng, "2024-04-02T00:00:00Z")            # first check: no record
    eng.om.reconcile()                           # second check confirms, then the same client id is sent again
    assert br.submitted == [o.client_order_id] and o.submit_attempts == 2
    step(eng, "2024-04-02T00:30:00Z")
    assert o.client_order_id in br.submitted and br.submitted.count(o.client_order_id) == 1
    st.close()


def test_never_received_entry_expires_after_its_window(tmp_path):
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-01T23:00:00Z")
    br.lose_request, br.lookup_down = 1, True
    seq(eng, "2024-04-01T23:00:00Z", "2024-04-02T01:00:00Z")
    assert next(iter(eng.om.orders.values())).state == OrderState.UNKNOWN
    br.lookup_down = False
    step(eng, "2024-04-02T01:30:00Z"), step(eng, "2024-04-02T02:00:00Z")
    assert br.submitted == [] and eng.trades["r:T0001"].status == "CANCELED" and cash_of(eng) == 10
    assert eng.ledger.reserved("BTCUSDT") == 0
    st.close()


def test_partial_fill_during_downtime_then_duplicates(tmp_path):
    st, eng, br = setup(tmp_path, costs=CostConfig(partial_fill_every=1))
    seq(eng, START, "2024-04-01T23:00:00Z")
    step(eng, AT, opens=False)                    # order accepted, then the engine stops
    for s, i in opens_at(eng, parse_iso(AT)):
        br.on_open(s, i)                          # the venue fills the first half while nobody listens
    e2 = restart(eng, parse_iso(AT) + timedelta(minutes=10))
    br.duplicate = True
    e2.recover()
    t = e2.trades["r:T0001"]
    assert t.entry_qty == D("0.00006") and t.status == "OPEN"
    assert e2.ledger.available("BTCUSDT")[1] > 0                                    # the open half is still reserved
    # a second crash straight after recovery changes nothing
    e3 = restart(e2, e2.now())
    e3.recover()
    assert e3.trades["r:T0001"].entry_qty == D("0.00006") and st.one("SELECT COUNT(*) FROM fills")[0] == 1
    seq(e3, AT, "2024-04-02T00:30:00Z")
    assert e3.trades["r:T0001"].entry_qty == D("0.00012") and st.one("SELECT COUNT(*) FROM fills")[0] == 2
    assert e3.ledger.reconcile(e3.now(), br.positions()) == []
    st.close()


def test_late_fill_during_cancellation_is_booked(tmp_path):
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-01T23:00:00Z")
    step(eng, AT, opens=False)
    o = next(iter(eng.om.orders.values()))
    live = br.live[o.client_order_id]
    br.cancel = lambda cid: br.cancels.append(cid)          # the venue is slow to confirm
    eng.om.request_cancel(o, "test cancel")
    assert o.state == OrderState.CANCEL_REQUESTED and eng.ledger.reserved("BTCUSDT") > 0
    br._fill(live, D("0.00012"), D(60000), D(60000), D(0), D(0), parse_iso(AT) + timedelta(seconds=2), "race")
    eng.om.drain()
    t = eng.trades["r:T0001"]
    assert o.state == OrderState.FILLED and t.status == "OPEN" and cash_of(eng) == 10 - D("7.2")
    # a fill reported after the order was closed locally is still economically real and still booked once
    st.close()


def test_fill_after_local_close_is_booked_and_flagged(tmp_path):
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-01T23:00:00Z")
    step(eng, AT, opens=False)
    o = next(iter(eng.om.orders.values()))
    eng.om.request_cancel(o, "test"), eng.om.drain()
    assert eng.trades["r:T0001"].status == "CANCELED"
    ev = BrokerEvent("FILL", o.client_order_id, parse_iso(AT) + timedelta(seconds=3), "x", "late-1", D("0.00012"), D(60000), D(0), "USDT")
    eng.om.handle(ev), eng.om.handle(ev)
    assert st.one("SELECT COUNT(*) FROM fills")[0] == 1 and cash_of(eng) == 10 - D("7.2")
    t = eng.trades["r:T0001"]
    assert t.status == "OPEN" and t.trade_id in eng.open and t.original_deadline is not None    # it is owned, dated and will be managed
    assert st.one("SELECT COUNT(*) FROM incidents WHERE kind='LATE_FILL'")[0] == 1
    st.close()


def test_crash_between_intent_and_sending(tmp_path):
    class Crash(Exception):
        pass
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-01T23:00:00Z")
    eng.om.submit = lambda o: (_ for _ in ()).throw(Crash())
    with pytest.raises(Crash):
        step(eng, AT)
    assert states(st) == ["INTENT"] and st.one("SELECT COUNT(*) FROM reservations WHERE status='active'")[0] == 1
    e2 = restart(eng, parse_iso(AT))
    e2.recover()
    assert states(st) == ["INTENT", "CANCELED"] and e2.ledger.reserved("BTCUSDT") == 0 and br.submitted == []
    st.close()


def test_restart_in_the_middle_gives_the_same_books(tmp_path):
    """One run with four restarts ends with exactly the same records as an uninterrupted run."""
    path = {"2024-04-02T06:00:00Z": 60600, "2024-04-03T06:00:00Z": 61000}
    out = []
    for i, cuts in enumerate(([], ["2024-04-01T23:30:00Z", "2024-04-02T12:00:00Z", "2024-04-02T23:30:00Z", "2024-04-03T00:00:00Z"])):
        st, eng, br = setup(tmp_path / str(i), path=path)
        a = parse_iso(START)
        for c in [*cuts, END]:
            eng._schedule = []
            eng.run(a, parse_iso(c))
            a = parse_iso(c)
            if c != END:
                eng = restart(eng, a)
                eng.recover()
        eng.finish(parse_iso(END))
        out.append([[tuple(r) for r in st.all(q)] for q in (
            "SELECT decision_id, action, reason_code, known_at FROM decisions ORDER BY decision_id", "SELECT exec_key, qty, price, known_at FROM fills ORDER BY exec_key",
            "SELECT event_id, event_type, payload FROM journal ORDER BY seq", "SELECT known_at, equity_usd, nlv_usd FROM snapshots ORDER BY snapshot_id")])
        assert {r[0] for r in st.all("SELECT status FROM reconciliations")} == {"OK"}
        st.close()
    assert out[0] == out[1]


@pytest.mark.parametrize("cat", ["LONG"])
def test_both_halts_survive_restarts_and_only_a_manual_reset_clears_a_drawdown(tmp_path, cat):
    st, eng, br = setup(tmp_path, cat, {"2024-04-02T06:00:00Z": 55000, "2024-04-03T06:00:00Z": 44000}, stop="50000")
    seq(eng, START, "2024-04-02T08:00:00Z")
    assert eng.halted("BTCUSDT") == "DAILY_LOSS_HALT"                         # 0.6 of 10 dollars is 6%
    until = eng.scopes["BTCUSDT"].halt_until
    e2 = restart(eng, parse_iso("2024-04-02T08:00:00Z"))
    e2.recover()
    assert e2.halted("BTCUSDT") == "DAILY_LOSS_HALT" and e2.scopes["BTCUSDT"].halt_until == until == parse_iso("2024-04-02T06:30:00Z") + timedelta(hours=24)
    seq(e2, "2024-04-02T08:00:00Z", "2024-04-03T06:00:00Z")
    assert e2.halted("BTCUSDT") == "DAILY_LOSS_HALT"
    seq(e2, "2024-04-03T06:00:00Z", "2024-04-05T12:00:00Z")
    assert e2.halted("BTCUSDT") == "DRAWDOWN_HALT"                            # 19% below the high
    e3 = restart(e2, parse_iso("2024-04-05T12:00:00Z"))
    e3.recover()
    assert e3.halted("BTCUSDT") == "DRAWDOWN_HALT"
    with pytest.raises(ValueError):
        e3.reset_drawdown("BTCUSDT", "", "")
    for sc in ("BTCUSDT", "PORTFOLIO"):
        e3.reset_drawdown(sc, "owner", "reviewed the loss")
    assert e3.halted("BTCUSDT") is None
    e = doc(st.one("SELECT payload FROM journal WHERE event_type='DRAWDOWN_RESET'"), "payload")
    assert (e["operator"], e["why"]) == ("owner", "reviewed the loss") and D(e["old_high"]) == 10
    st.close()


def test_backup_restore_and_migration_with_an_open_yearly_position(tmp_path):
    """Copy a half finished yearly trade into a version 1 database, migrate it and let the engine carry on."""
    st, eng, br = setup(tmp_path, "LONG")
    seq(eng, START, "2024-04-03T00:00:00Z")
    st.backup(tmp_path / "copy.sqlite")
    old = Store(tmp_path / "v1.sqlite", "offline", target_version=1)
    assert old.one("SELECT MAX(version) FROM schema_migrations")[0] == 1
    old.conn.execute("ATTACH ? AS src", (str(tmp_path / "copy.sqlite"),))
    for (t,) in old.all("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT IN ('meta','schema_migrations')"):
        old.conn.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t}")
    old.close()
    new = Store(tmp_path / "v1.sqlite", "offline")
    assert new.one("SELECT MAX(version) FROM schema_migrations")[0] == MIGRATIONS[-1][0] > 1
    st.close()
    eng.store = new
    e2 = restart(eng, parse_iso("2024-04-03T00:00:00Z"))
    e2.recover()
    t = e2.trades["r:T0001"]
    assert t.status == "OPEN" and t.category == "LONG" and iso(t.original_deadline) == "2025-04-01T23:30:00Z" and t.forecast_id
    assert [o.state for o in e2.om.for_trade(t.trade_id, "protect")] == [OrderState.ACKNOWLEDGED]
    seq(e2, "2024-04-03T00:00:00Z", "2024-04-04T00:00:00Z")
    assert e2.ledger.reconcile(e2.now(), br.positions()) == []
    new.close()


def test_a_database_belongs_to_one_mode(tmp_path):
    Store(tmp_path / "x.sqlite", "paper").close()
    with pytest.raises(ModeMismatch):
        Store(tmp_path / "x.sqlite", "live")
    with pytest.raises(ModeMismatch):
        Store(tmp_path / "x.sqlite", "offline")


def test_read_only_connection_cannot_write(tmp_path):
    st, eng, br = setup(tmp_path)
    seq(eng, START, "2024-04-02T01:00:00Z")
    c = open_readonly(tmp_path / "offline.sqlite")
    for q in ("INSERT INTO meta VALUES('a','b')", "UPDATE orders SET state='FILLED'", "DELETE FROM reservations", "PRAGMA user_version=3"):
        with pytest.raises(sqlite3.OperationalError):
            c.execute(q)
    c.close(), st.close()


def test_a_review_that_runs_after_its_window_never_extends(tmp_path):
    st, eng, br = setup(tmp_path, path={"2024-04-02T06:00:00Z": 59950})
    seq(eng, START, "2024-04-02T22:00:00Z")
    e2 = restart(eng, parse_iso("2024-04-03T09:00:00Z"))          # down across the deadline review at 23:30
    e2.build_schedule(parse_iso("2024-04-03T09:00:00Z"), parse_iso(END))
    e2.recover()
    step(e2, "2024-04-03T09:30:00Z")
    r = st.one("SELECT * FROM extension_reviews")
    assert r["reason_code"] == "REVIEW_LATE" and e2.trades["r:T0001"].extensions == 0
    assert e2.trades["r:T0001"].status == "CLOSED"
    assert st.one("SELECT reason_code FROM decisions WHERE scheduled_for=? AND action='SKIP'", (NEXT,))[0] == "MISSED_WINDOW"
    st.close()


_ = json


def test_venue_price_correction_is_a_new_entry_and_applies_once(tmp_path):
    st, eng, br = setup(tmp_path, "LONG")
    seq(eng, START, "2024-04-02T01:00:00Z")
    f = st.one("SELECT * FROM fills")
    cid = st.one("SELECT client_order_id FROM orders WHERE purpose='entry'")[0]
    ev = BrokerEvent("CORRECTION", cid, eng.now(), None, f["exec_key"], D("0.00012"), D(59000), reason="corr-1")
    eng.om.handle(ev), eng.om.handle(ev)
    assert cash_of(eng) == 10 - D("0.00012") * 59000 and eng.ledger.lots["r:T0001"].cost_quote == D("7.08")
    assert D(st.one("SELECT price FROM fills")[0]) == 60000                # the first report stays on record
    assert st.one("SELECT COUNT(*) FROM journal WHERE event_type='FILL_CORRECTION'")[0] == 1 and eng.ledger.reconcile(eng.now(), br.positions()) == []
    eng.om.handle(BrokerEvent("CORRECTION", cid, eng.now(), None, f["exec_key"], D(0), D(0), reason="bust-1"))
    assert eng.blocked and cash_of(eng) == 10 - D("0.00012") * 59000       # a bust is never booked automatically
    with pytest.raises(ValueError):
        eng.clear_review("FILL_CORRECTION_REVIEW", "", "")
    assert eng.clear_review("FILL_CORRECTION_REVIEW", "owner", "checked with the venue") == 1 and not eng.blocked
    st.close()


def test_venue_financing_is_shared_by_size_and_booked_once(tmp_path):
    st, eng, br = setup(tmp_path, "LONG")
    seq(eng, START, "2024-04-02T01:00:00Z")
    a = eng.post_broker_cash("financing", "BTC/USDT", D("-0.0123"), eng.now(), "tx-9", {})
    b = eng.post_broker_cash("financing", "BTC/USDT", D("-0.0123"), eng.now(), "tx-9", {})
    assert (a, b) == (True, False) and eng.trades["r:T0001"].financing_usd == D("-0.0123")
    assert eng.post_broker_cash("dividend", "SPY", D("1"), eng.now(), "tx-10", {}) is False       # nothing held there: not credited
    assert eng.value("BTCUSDT")["cash"] == 10 - D("7.2") - D("0.0123")
    st.close()

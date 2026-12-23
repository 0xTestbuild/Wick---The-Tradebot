"""The rules on the computer, with a recorded wire and a clock moved by hand."""
from decimal import Decimal as D

import pytest
from conftest import Rig

from wick_companion import wick_proto as proto
from wick_companion.bridge import AUTO_PHRASE, closed_card
from wick_companion.desk import Closed, LiveRefused, Refused, usd
from wick_companion.simulator import SimDesk


def n_orders(r):
    return r.desk.broker.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]


def test_entries_start_paused_and_need_the_owner(rig):
    rig.plug(resume=False)
    p = rig.look("plan", "ACME")
    rig.approve(p)
    assert rig.last("card")["title"] == "NOT SENT" and n_orders(rig) == 0
    rig.b.receive({"t": "resume"})
    rig.approve(rig.look("plan", "ACME"))
    assert n_orders(rig) == 1


@pytest.mark.parametrize("change", ["digest", "id", "old", "price", "paused", "streaming", "turned", "stale"])
def test_an_approval_only_covers_the_exact_fresh_preview(rig, change):
    rig.plug()
    p = dict(rig.look("plan", "ACME"))
    if change == "digest":
        p["total"] = "$1.00"
    elif change == "id":
        p["id"] = "0" * 12
    elif change == "old":
        rig.go(62)
    elif change == "price":
        rig.desk.market.move("ACME")
    elif change == "paused":
        rig.b.receive({"t": "pause"})
    elif change == "streaming":
        rig.b.set("streaming", True)
    elif change == "turned":
        rig.b.receive({"t": "turn", "n": 1})
    elif change == "stale":
        rig.desk.market.frozen = True
        rig.go(6)
    rig.approve(p)
    rig.go(3)
    assert n_orders(rig) == 0


def test_the_same_approval_many_times_is_one_order(rig):
    rig.plug()
    p = rig.look("plan", "ACME")
    for _ in range(5):
        rig.approve(p)
    rig.go(3)
    rig.approve(p)
    assert n_orders(rig) == 1 and rig.desk.broker.submissions == 1 and rig.desk.balance("ACME") == 0


def test_lost_reply_is_reconciled_and_not_resent(rig):
    rig.plug()
    rig.desk.broker.fault = "lost_reply"
    rig.approve(rig.look("plan", "ACME"))
    assert rig.desk.db.execute("SELECT state FROM intents").fetchone()[0] == "UNKNOWN" and rig.last("card")["big"] == "NO REPLY YET"
    rig.go(3)
    assert rig.desk.lot("ACME").qty == 1 and rig.desk.broker.submissions == 1 and n_orders(rig) == 1


def test_lost_request_is_reported_as_not_filled(rig):
    rig.plug()
    rig.desk.broker.fault = "lost_request"
    rig.approve(rig.look("plan", "ACME"))
    rig.go(1)
    assert rig.last("card")["big"] == "NOT FILLED" and n_orders(rig) == 0 and rig.desk.balance("ACME") == 10


def test_nothing_is_approved_while_an_order_is_uncertain(rig):
    rig.plug()
    p = rig.look("plan", "BOLT")
    rig.b.checking = True
    rig.approve(p)
    assert n_orders(rig) == 0
    rig.b.receive({"t": "resume"})
    rig.b.press()
    rig.b.view = 2
    rig.b.press()
    assert rig.last("card")["title"] == "CHECKING"


def test_silence_pauses_and_the_protective_exit_still_works(rig):
    rig.plug()
    rig.approve(rig.look("plan", "ACME"))
    rig.go(2)
    assert rig.desk.lot("ACME")
    rig.go(3.5, alive=False)
    assert not rig.b.linked and rig.b.paused and rig.desk.paused
    rig.desk.market.fixed["ACME"] = D("9.00")
    rig.go(3, alive=False)
    assert rig.desk.lot("ACME") is None and rig.desk.balance("ACME") == D("8.90")
    with pytest.raises(Refused):
        rig.desk.submit("x", rig.desk.offer(rig.desk.plans()[1]))
    rig.plug(resume=False)
    assert rig.b.paused


def test_pause_allows_an_exit_but_no_entry(rig):
    rig.plug()
    rig.approve(rig.look("plan", "ACME"))
    rig.go(2)
    rig.b.receive({"t": "pause"})
    rig.approve(rig.look("plan", "BOLT"))
    assert n_orders(rig) == 1
    rig.approve(rig.look("holding", "ACME"))
    assert n_orders(rig) == 2


@pytest.mark.parametrize("moment", ["sent", "filled at the broker"])
def test_companion_restart_keeps_every_order_once(tmp_path, moment):
    a = Rig(tmp_path)
    a.plug()
    a.approve(a.look("plan", "ACME"))
    if moment != "sent":
        a.clock.t += 5
        a.desk.broker.work()                # the broker filled it, and the companion stops before it hears of that
    a.desk.close()
    b = Rig(tmp_path)
    b.plug(resume=False)
    b.go(3)
    assert b.b.paused and n_orders(b) == 1 and b.desk.balance("ACME") == 0
    assert b.desk.db.execute("SELECT COUNT(*) FROM entries WHERE symbol='ACME'").fetchone()[0] == 3       # funding, buy, fee
    b.desk.close()


def test_automatic_entries_need_the_phrase_and_stop_with_pause(rig):
    rig.plug()
    assert not rig.b.set_auto(True, "yes")
    rig.go(1)
    assert n_orders(rig) == 0
    assert rig.b.set_auto(True, AUTO_PHRASE)
    rig.b.receive({"t": "pause"})
    rig.go(2)
    assert n_orders(rig) == 0
    rig.b.receive({"t": "resume"})
    rig.go(2)
    assert n_orders(rig) == 3 and rig.last("status")["state"] in ("AUTO", "PENDING")


def test_streaming_sends_no_money_and_survives_turning(rig):
    rig.plug()
    rig.approve(rig.look("plan", "ACME"))
    rig.b.set("streaming", True)
    rig.b.status()
    rig.b.show(force=True)
    k = len(rig.sent)
    rig.go(2)
    rig.b.receive({"t": "turn", "n": 3})
    text = repr(rig.sent[k:])
    assert "$" not in text and "ACME" not in text and rig.b.streaming


def test_extension_shows_category_dates_and_reason(rig):
    rig.plug()
    rig.approve(rig.look("plan", "BOLT"))
    rig.go(9)
    rig.b.pinned = None
    rig.b.view = next(i for i, (k, _) in enumerate(rig.b.views()) if k == "holding")
    c = rig.b.card()
    assert c["title"] == "BOLT MID TERM" and c["lines"][1] == "DUE 26-02-05 > 26-02-12" and "EXTENDED" in c["lines"][2]


def test_other_protocol_version_gets_only_an_answer(rig):
    rig.b.receive({"t": "hello", "v": 99, "model": "tux"})
    rig.b.receive({"t": "press"})
    assert [m["t"] for m in rig.sent] == ["welcome"] and not rig.b.linked


def test_live_is_refused():
    d = SimDesk()
    d.mode = "LIVE"
    with pytest.raises(LiveRefused):
        Rig(desk=d)


def test_result_card_keeps_price_and_money_apart():
    c = closed_card(Closed("ACME", "SHORT", 1, D("9.90"), D("9.95"), D("0.20"), D("-0.15"), D("9.85")))
    assert (c["title"], c["title_tone"], c["big"], c["big_tone"]) == ("PRICE UP 0.5%", "good", "YOU LOST $0.15", "bad")
    assert len(c["big"]) <= 17


def test_demo_starts_without_an_account():
    r = Rig()
    r.b.desk = None
    r.b.open_demo = lambda: r.desk
    r.plug(resume=False)
    assert r.last("card")["title"] == "TRY A DEMO?"
    r.b.receive({"t": "press"})
    assert r.b.desk is r.desk and r.last("card")["title"] == "ACME SHORT TERM"


def test_noise_on_the_wire_is_dropped():
    lines = proto.Lines()
    good = proto.encode({"t": "press"})
    bad = good.replace(b"press", b"pause")
    assert [m["t"] for m in lines.feed(b"\xff\x00junk\n" + bad + good[:5])] == [] and [m["t"] for m in lines.feed(good[5:])] == ["press"]
    assert list(lines.feed(b"x" * 5000 + b"\n" + good)) == [{"t": "press"}]


def test_home_shows_the_open_result(rig):
    rig.plug()
    c = rig.last("card")
    assert (c["label"], c["amount"], c["tone"], c["foot"]) == ("OPEN P&L USD", "$0.00", "", "No open trade")
    rig.approve(rig.look("plan", "ACME"))
    rig.go(5)
    rig.b.pinned, rig.b.view = None, 0
    c = rig.b.card()
    assert c["amount"] == usd(sum(h.estimate for h in rig.desk.holdings()), True) != "$0.00"
    assert c["tone"] == "bad" and c["amount"].startswith("-")       # the fees come first
    rig.b.set("streaming", True)
    assert "amount" not in rig.b.card()

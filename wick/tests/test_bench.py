"""The real firmware on the virtual robot, a serial link and the companion. This proves the programs, not the electronics."""
import os
from decimal import Decimal as D
from pathlib import Path

import pytest

from wick_companion.bridge import MODELS

SHOTS = os.environ.get("WICK_SHOTS")


def shot(b, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        (Path(SHOTS) / f"{name}.png").write_bytes(b.robot.get("screen.png"))


def buy_acme(b, name="", approve=True):
    b.see("PAUSED")
    shot(b, name + "1-start")
    b.key("pause", 1.2)
    b.see("READY")
    b.turn(1)
    b.see("ACME SHORT TERM", "BUY 1", "$9.90")
    shot(b, name + "2-plan")
    b.key("dial", 0.1)
    b.see("SIM", "BUY ACME", "1 @ 9.90", "MARKET", "FEE $0.10", "TOTAL $10.00", "HOLD DIAL TO APPROVE")
    b.wait(0.5)
    shot(b, name + "3-preview")
    if approve:
        b.key("dial", 1.4)


def orders(b):
    return b.desk.broker.db.execute("SELECT client_id, side, state FROM orders").fetchall()


@pytest.mark.parametrize("model", MODELS)
def test_ten_dollar_trade_on_every_model(bench, model):
    b = bench(model)
    b.plug()
    buy_acme(b, f"{model}-")
    b.see("SIM", "BUY ACME", "FILLED", "FEE $0.10")
    shot(b, f"{model}-4-filled")
    b.until(lambda: b.desk.market.price("ACME") == D("9.95"))
    b.turn(1)
    for _ in range(9):
        if "EST. IF SOLD" in b.words():
            break
        b.turn(1)
    b.see("ACME SHORT TERM", "EST. IF SOLD -$0.15", "DUE 2026-01-06")
    shot(b, f"{model}-5-holding")
    b.key("dial", 0.1)
    b.see("SELL ACME", "1 @ 9.95", "FEE $0.10", "TOTAL $9.85")
    b.wait(0.5)
    b.key("dial", 1.4)
    b.see("SIM", "PRICE UP 0.5%", "YOU LOST $0.15", "IN 9.90 OUT 9.95", "FEES $0.20", "ACME CASH $9.85")
    shot(b, f"{model}-6-result")
    assert b.desk.balance("ACME") == D("9.85")
    assert [(o["side"], o["state"]) for o in orders(b)] == [("BUY", "FILLED"), ("SELL", "FILLED")]


def test_double_press_makes_one_order(bench):
    b = bench()
    b.plug()
    buy_acme(b)
    b.key("dial", 0.05)
    b.key("dial", 1.4)                      # and once more, held to the end
    b.wait(1)
    assert len(orders(b)) == 1 and b.desk.broker.submissions == 1
    assert b.desk.balance("ACME") == 0


def test_cable_pulled_after_submission(bench):
    b = bench()
    b.plug()
    buy_acme(b)
    assert len(orders(b)) == 1
    b.robot.do(usb=False)
    b.until(lambda: not b.b.linked)
    assert b.b.paused and b.b.why == "USB LOST" and b.desk.paused
    b.see("NO LINK", "LINK LOST")
    shot(b, "unplugged")
    b.until(lambda: b.desk.lot("ACME"))     # the fill arrives without the robot
    b.plug()
    b.see("PAUSED")                         # entries stay paused until the owner resumes
    assert len(orders(b)) == 1 and b.desk.broker.submissions == 1 and b.desk.balance("ACME") == 0
    b.turn(2)
    b.key("dial", 0.1)
    b.see("BUY BOLT", "FIRST HOLD PAUSE")
    shot(b, "paused-preview")
    b.wait(0.5)
    b.key("dial", 1.4)
    assert len(orders(b)) == 1


def test_streaming_hides_money_and_locks(bench):
    b = bench()
    b.plug()
    buy_acme(b, approve=False)
    b.b.set("streaming", True)
    b.b.status()
    b.b.show(force=True)
    w = b.see("ON STREAM", "Approvals are locked", "SIM")
    assert "$" not in w and "ACME" not in w
    shot(b, "streaming")
    b.key("dial", 1.4)
    b.turn(2)
    w = b.see("ON STREAM")
    assert "$" not in w and not orders(b)
    b.key("dial", 0.1)
    b.see("Press again to leave")
    b.key("dial", 0.1)
    b.until(lambda: not b.b.streaming)


def test_order_states_and_stale_look_different(bench):
    b = bench()
    b.desk.broker.fault = "partial"
    b.desk.broker.fill_after_s = 2.5                       # each state stays long enough for a slow computer to see it
    b.plug()
    buy_acme(b)
    b.see("PENDING")
    shot(b, "pending")
    b.see("PARTIAL FILL", "0.4 of 1")
    shot(b, "partial")
    b.see("FILLED")
    b.desk.broker.fault = "reject"
    b.b.view = 2
    b.b.pinned = None
    b.b.press()
    b.see("BUY BOLT")
    b.wait(0.5)
    b.key("dial", 1.4)
    b.see("REJECTED", "Money unchanged")
    shot(b, "rejected")
    b.desk.market.frozen = True
    b.see("STALE DATA", seconds=10)
    b.key("dial", 0.1)
    b.key("dial", 0.1)
    b.see("STALE DATA", "No new order until")
    shot(b, "stale")


def test_dial_unplugged_pauses(bench):
    b = bench()
    b.plug()
    b.see("PAUSED")
    b.key("pause", 1.2)
    b.see("READY")
    b.robot.do(dial_present=False)
    b.see("DIAL MISSING")
    b.until(lambda: b.b.paused)
    b.robot.do(dial_present=True)
    b.see("PAUSED")

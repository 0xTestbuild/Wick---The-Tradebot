"""Decides what the robot shows and what a press may do. All authority is here on the computer, none in the robot.

An order leaves only when all of this holds: a preview issued in this connection, its exact fingerprint, still fresh and unused,
nothing uncertain, streaming mode off, entries not paused (for an entry), and the trading program's own checks at that moment.
"""
from __future__ import annotations

import secrets
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from . import pace
from . import wick_proto as proto
from .desk import (CENT, EXPIRED, FILLED, OPEN_STATES, PARTIAL, PENDING, REJECTED, UNKNOWN, Closed, Desk, Holding, LiveRefused, Offer, OrderView, Plan, Refused, money, num, usd)

MODELS = ("shiftforge", "nightveil", "tux", "raster", "keycap", "drake")
PREVIEW_S = 60
AGAIN = 10                      # so often an order that nobody answered is worked out again with the price of the moment
LINK_S = 3.0
STATUS_S = 0.5
AUTO_PHRASE = "TRADE WITHOUT ASKING ME"
UP = {1: "UP", -1: "DOWN", 0: "FLAT"}


def closed_card(c: Closed) -> dict[str, Any]:
    """Both facts at a glance, in words and not only in colour: what the price did, and what the owner got."""
    move = (c.sold > c.bought) - (c.sold < c.bought)
    pct = abs((c.sold / c.bought - 1) * 100)
    net = c.net.quantize(CENT)
    got = "YOU GAINED" if net > 0 else "YOU LOST" if net < 0 else "YOU BROKE EVEN"
    return {"kind": "closed", "title": f"PRICE {UP[move]}" + (f" {pct:.1f}%" if move else ""), "title_tone": {1: "good", -1: "bad", 0: ""}[move],
            "big": got + (f" {usd(abs(net))}" if net else ""), "big_tone": "good" if net > 0 else "bad" if net < 0 else "",
            "lines": [f"{'IN' if c.direction > 0 else 'SHORT'} {money(c.bought)} OUT {money(c.sold)}", f"FEES {usd(c.fees)} REALIZED"], "foot": f"{c.symbol[:8]} CASH {usd(c.cash)}"}


class Bridge:
    def __init__(self, desk: Desk | None, send: Callable[[dict], None], *, open_demo: Callable[[], Desk] | None = None, model: str | None = None,
                 clock: Callable[[], float] = pace.now, level: int = 4, quiet: bool = False, streaming: bool = False,
                 save: Callable[[str, Any], None] = lambda k, v: None, log: Callable[[str], None] = lambda s: None,
                 tell: Callable[[Any, Any], None] = lambda desk, x: None):
        self.send, self.open_demo, self.model, self.clock, self.save, self.log = send, open_demo, model, clock, save, log
        self.tell = tell                        # the owner should hear of this trade: a filled order or a finished trade
        self.level, self.quiet, self.streaming, self.auto = level, quiet, streaming, False
        self.desk: Desk | None = None
        if desk is not None:
            self.use(desk)
        self.linked = False
        self.heard = -100.0
        self.status_at = -100.0
        self.last_status: dict | None = None
        self.paused, self.why = True, "START"
        self.checking = True
        self.view = 0
        self.editing: int | None = None
        self.offer: tuple[str, Offer, dict, float] | None = None
        self.used: dict[str, str] = {}
        self.again = 0
        self.working: OrderView | None = None
        self.pinned: dict | None = None         # a card that stays until the owner turns or presses
        self.leave_at = -100.0
        self.last_card: dict | None = None
        self.dial_ok = True

    def use(self, desk: Desk) -> None:
        from .live import allow, named_right
        if not named_right(desk):
            raise LiveRefused("This account can't be used")
        if desk.mode == "LIVE":
            allow(desk.broker)
        self.desk = desk
        desk.set_paused(True, "START")

    # --- connection ---
    def connected(self) -> None:
        self.linked, self.heard = True, self.clock()
        self.send({"t": "welcome", "v": proto.VERSION})
        self.checking, self.offer, self.last_card, self.last_status, self.pinned = True, None, None, None, None
        self.view, self.editing = 0, None
        self.reconcile()
        self.status()
        self.show()

    def disconnected(self) -> None:
        """New entries stop here, on the computer, because the robot can no longer say anything. Exits go on."""
        if self.linked:
            self.log("USB link lost: new entries are paused, protective exits continue")
        self.linked, self.offer = False, None
        self.checking = True
        self.pause("USB LOST")

    def pause(self, why: str) -> None:
        if not self.paused:
            self.log(f"paused: {why}")
        self.paused, self.why, self.offer = True, why, None
        if self.desk:
            self.desk.set_paused(True, why)

    def resume(self, app: bool = False) -> None:
        """From the robot, or from the app's own window for an owner without a robot at hand."""
        if self.desk and (self.linked or app) and not self.checking and not self.streaming and self.dial_ok:
            self.paused, self.why = False, ""
            self.desk.set_paused(False, "")
            self.log("resumed by the owner")

    def reconcile(self) -> None:
        self.checking = not self.desk.reconcile() if self.desk else False

    # --- messages from the robot ---
    def receive(self, m: dict) -> None:
        self.heard = self.clock()
        t = m["t"]
        if t == "hello":
            if m.get("v") != proto.VERSION:
                self.send({"t": "welcome", "v": proto.VERSION})
                return
            if self.model is None and m.get("model") in MODELS:
                self.model = m["model"]
            if self.linked:
                self.disconnected()             # the robot restarted
            self.connected()
        elif not self.linked:
            return
        elif t == "turn" and isinstance(m.get("n"), int):
            self.turn(max(-10, min(10, m["n"])))
        elif t == "press":
            self.press()
        elif t == "approve":
            self.approve(m.get("id"), m.get("digest"))
        elif t == "pause":
            self.pause("PAUSE KEY")
            self.status()
            self.show()
        elif t == "resume":
            self.resume()
            self.status()
            self.show()
        elif t == "alive" and m.get("dial") is False and self.dial_ok:
            self.dial_ok = False
            self.pause("DIAL MISSING")
        elif t == "alive" and m.get("dial") is True:
            self.dial_ok = True

    def views(self) -> list[tuple[str, Any]]:
        if self.desk is None:
            return [("welcome", None), ("settings", None)]
        out: list[tuple[str, Any]] = [("idle", None)]
        plans = self.desk.plans()
        if len(plans) > 8:                                      # a long list starts with what can be bought and shows a few that wait. What is owned has its own cards
            plans = [*(p for p in plans if p.ready), *[p for p in plans if not p.ready and p.headline not in ("HOLD", "SELL")][:6]]
        out += [("plan", p) for p in plans]
        out += [("holding", h) for h in self.desk.holdings()]
        return out + [("cash", None), ("settings", None)]

    def here(self) -> tuple[str, Any]:
        v = self.views()
        self.view %= len(v)
        return v[self.view]

    def turn(self, n: int) -> None:
        self.offer, self.pinned = None, None
        if self.streaming:
            self.leave_at = -100.0
        elif self.editing == 0:
            self.set("level", max(1, min(10, self.level + n)))
        elif self.editing == 1:
            self.set("quiet", not self.quiet)
        elif self.editing == 2:
            self.set("streaming", True)
            self.editing = None
        else:
            self.view += n
        self.status()
        self.show(force=True)

    def set(self, k: str, v: Any) -> None:
        if k == "streaming" and v:
            self.offer = None
        setattr(self, k, v)
        self.save(k, v)

    def press(self) -> None:
        if self.streaming:
            if self.clock() - self.leave_at < 5:
                self.set("streaming", False)
                self.leave_at = -100.0
            else:
                self.leave_at = self.clock()
            self.status()
            self.show(force=True)
            return
        if self.pinned:
            self.pinned = None
            self.show(force=True)
            return
        kind, x = self.here()
        if kind == "welcome":
            if self.open_demo:
                self.use(self.open_demo())
                self.reconcile()
                self.view = 1
                self.log("demo started: simulated funds, no account")
        elif kind == "idle":
            self.view = 1
        elif kind == "settings":
            self.editing = 0 if self.editing is None else self.editing + 1 if self.editing < 2 else None
        elif kind in ("plan", "holding"):
            try:
                o = self.desk.offer(x) if kind == "plan" else self.desk.exit_offer(x)
                if o is not None:
                    self.preview(o)
                elif x.extended:
                    self.pin({"title": "WHY EXTENDED", "title_tone": "info", "lines": wrap(x.why), "foot": "Press to go back"})
            except Refused as e:
                self.pin({"title": "NOT NOW", "title_tone": "warn", "lines": wrap(str(e))})
            return
        self.status()
        self.show(force=True)

    # --- preview and approval ---
    def preview(self, o: Offer) -> None:
        if self.checking or not self.desk.fresh():
            self.pin({"title": "STALE DATA" if not self.checking else "CHECKING", "title_tone": "warn", "lines": ["No new order until", "the data is current."]})
            return
        p = {"id": secrets.token_hex(6), "mode": self.desk.mode, "side": o.side, "symbol": o.symbol, "qty": num(o.qty), "type": o.type, "price": money(o.price),
             "fee": usd(o.fee), "total": usd(o.total)}
        self.offer, self.again = (p["id"], o, p, self.clock() + PREVIEW_S), 0
        self.send({"t": "preview", **p, "ttl": PREVIEW_S, "opens": o.opens})
        self.last_card = None

    def renew(self) -> None:
        """Nobody answered in time. If the idea still holds, the same order is shown again with today's price, not refused as too late."""
        (_, o, *_), self.offer = self.offer, None
        n, self.again = self.again + 1, 0
        try:
            if n > AGAIN or (o.opens and self.paused):
                raise Refused("")
            if (o.ref or {}).get("own"):
                x = self.desk.own_pick(o.symbol)
            elif o.opens:
                x = self.desk.offer(next(p for p in self.desk.ready() if p.symbol == o.symbol))
            else:
                x = self.desk.exit_offer(next(h for h in self.desk.holdings() if h.symbol == o.symbol))
            if x is None:
                raise Refused("")
            self.preview(x)
            self.again = n
        except (Refused, StopIteration):
            self.show(force=True)

    def approve(self, pid: Any, digest: Any) -> None:
        if pid in self.used:                                    # the same approval again: show that order, send nothing
            self.show_order(self.desk.find(self.used[pid]))
            return
        why = None
        if self.offer is None or self.offer[0] != pid:
            why = "That preview is gone"
        else:
            _, o, p, end = self.offer
            if digest != proto.digest(p):
                why = "Screen and order differ"
            elif self.clock() > end:
                why = "The preview expired"
            elif self.streaming:
                why = "Streaming mode is on"
            elif self.checking:
                why = "Still checking orders"
            elif self.paused and o.opens:
                why = "New entries are paused"
            elif not self.desk.current(o):
                why = "The price changed"
        if why:
            self.offer = None
            self.pin({"title": "NOT SENT", "title_tone": "warn", "lines": wrap(why) + ["Look at it again."]})
            return
        self.offer = None
        intent = self.used[pid] = f"wick-{pid}"
        try:
            self.desk.submit(intent, o)
        except Refused as e:
            del self.used[pid]
            self.pin({"title": "NOT SENT", "title_tone": "warn", "lines": wrap(str(e))})
            return
        self.log(f"approved {intent}: {p['side']} {p['qty']} {p['symbol']} at {p['price']}, total {p['total']} ({p['mode']})")
        self.show_order(self.desk.find(intent))

    def set_auto(self, on: bool, phrase: str = "") -> bool:
        """Automatic entries need the full phrase and stop with every pause. The app gives the phrase itself for a practice account whose owner chose it."""
        self.auto = bool(on and phrase == AUTO_PHRASE)
        return self.auto

    def _automatic(self) -> None:
        if not (self.auto and self.desk) or self.paused or self.checking or self.streaming or self.offer or not self.desk.fresh():
            return
        for p in self.desk.ready():
            try:
                o = self.desk.offer(p)
                intent = f"auto-{secrets.token_hex(6)}"
                self.desk.submit(intent, o)
            except Refused:
                continue
            self.log(f"automatic {intent}: {o.side} {num(o.qty)} {o.symbol} ({self.desk.mode})")
            return                                              # one at a time, so an uncertain answer stops the next

    # --- screens ---
    def pin(self, card: dict) -> None:
        self.offer = None
        self.pinned = card
        self.status()
        self.show(force=True)

    def show_order(self, v: OrderView | None) -> None:
        if v is None:
            return
        self.working = v
        lines = {PENDING: ["Sent once.", "No fill reported yet."], PARTIAL: [f"{num(v.filled)} of {num(v.qty)} at {money(v.price)}", "The rest is working."],
                 FILLED: [f"{num(v.filled)} at {money(v.price)}", f"FEE {usd(v.fee)}"], REJECTED: wrap(v.reason or "The broker refused"),
                 UNKNOWN: ["No reply. Asking the", "broker, not resending."], EXPIRED: wrap(v.reason or "Not filled in time")}[v.state]
        word = {PARTIAL: "PARTIAL FILL", UNKNOWN: "NO REPLY YET", EXPIRED: "NOT FILLED"}.get(v.state, v.state)
        tone = {PENDING: "info", PARTIAL: "info", FILLED: "good", REJECTED: "bad"}.get(v.state, "warn")
        self.pin({"kind": "order", "title": f"{v.side} {v.symbol}", "big": word, "big_tone": tone, "lines": lines, "foot": "Money unchanged" if v.state in (REJECTED, EXPIRED) and not v.filled else ""})

    def card(self) -> dict:
        if self.streaming:
            again = self.clock() - self.leave_at < 5
            return {"title": "ON STREAM", "title_tone": "info", "lines": ["Money is hidden.", "Approvals are locked."], "foot": "Press again to leave" if again else "Press to leave"}
        if self.pinned:
            return self.pinned
        kind, x = self.here()
        if kind == "welcome":
            return {"title": "TRY A DEMO?", "lines": ["Pretend $10 per asset.", "No account needed."], "foot": "Press the dial to start"}
        if kind == "plan":
            p: Plan = x
            return {"title": f"{p.symbol} {p.horizon} TERM".strip(), "big": p.headline, "big_tone": "good" if p.ready else "dim", "lines": list(p.lines), "foot": "Press for the exact order" if p.ready else "Turn for the next plan"}
        if kind == "holding":
            h: Holding = x
            est = f"EST. IF SOLD {usd(h.estimate, True)}"
            lines = [est, f"DUE {h.first_due[2:]} > {h.due[2:]}", "EXTENDED: " + h.why] if h.extended else [f"{num(h.qty)} at {money(h.entry)}", est, f"DUE {h.due}"]
            if len(lines[2]) > 26:
                lines[2] = "EXTENDED, press for why"
            can = self.desk.exit_offer(h) is not None
            return {"title": f"{h.advice} {h.symbol}" if h.advice else f"{h.symbol} {h.horizon} TERM", "title_tone": "warn" if h.advice == "SELL" else "", "lines": lines, "foot": "Press to sell" if can else "Sold by its own rules"}
        if kind == "cash":
            return {"title": "CASH", "lines": [f"{s} {usd(c)}" for s, c in self.desk.cash()][:3], "foot": self.desk.name}
        if kind == "settings":
            rows = [f"Brightness {self.level}", f"Quiet lights {'on' if self.quiet else 'off'}", "Streaming mode off"]
            mark = [("> " if i == self.editing else "  ") + r for i, r in enumerate(rows)]
            return {"title": "SETTINGS", "lines": mark, "foot": "Press to choose" if self.editing is None else "Turn to change"}
        return self.home()

    def home(self) -> dict:
        """The result of everything that is open, after all fees, if it were sold now. Grey while the price or the records are in doubt."""
        held = self.desk.holdings()
        x = sum((h.estimate for h in held), Decimal(0)).quantize(CENT)
        tone = "dim" if self.checking or not self.desk.fresh() else "good" if x > 0 else "bad" if x < 0 else ""
        return {"kind": "idle", "label": "OPEN P&L USD", "amount": usd(x, True), "tone": tone, "foot": "Hold Pause to resume" if self.paused else "" if held else "No open trade"}

    def show(self, force: bool = False) -> None:
        if not self.linked or (self.offer and not force):
            return
        c = self.card()
        if force or c != self.last_card:
            self.last_card = dict(c)
            self.send({"t": "card", **c})

    def status(self) -> None:
        if not self.linked:
            return
        w = self.working.state if self.working and self.working.state in (*OPEN_STATES, FILLED, REJECTED) and (self.pinned or self.working.state in OPEN_STATES) else None
        stale = self.desk is not None and not self.desk.fresh()
        if self.streaming:
            s = ("STREAMING", "info", "")
        elif stale:
            s = ("STALE DATA", "warn", "STALE")
        elif self.checking or w == UNKNOWN:
            s = ("CHECKING", "warn", "UNKNOWN")
        elif w in (PENDING, PARTIAL):
            s = (w, "info", w)
        elif self.paused:
            s = ("|| PAUSED", "warn", "PAUSED")
        elif w in (FILLED, REJECTED):
            s = ("AUTO" if self.auto else "READY", "good" if w == FILLED else "", w)
        else:
            s = ("AUTO", "info", "") if self.auto else ("READY", "good", "")
        m = {"t": "status", "mode": self.desk.mode if self.desk else "PAPER", "state": s[0], "tone": s[1], "light": s[2], "paused": self.paused, "streaming": self.streaming,
             "level": self.level, "quiet": self.quiet, "model": self.model}
        self.last_status, self.status_at = m, self.clock()
        self.send(m)

    # --- time ---
    def tick(self) -> None:
        if self.linked and self.clock() - self.heard > LINK_S:
            self.disconnected()
        if self.desk:
            ev = self.desk.tick()
            for v in ev.orders:
                self.log(f"{v.intent}: {v.state}" + (f" {num(v.filled)} of {num(v.qty)}" if v.filled else "") + (f" ({v.reason})" if v.reason else ""))
                if self.linked and not self.streaming and not (self.offer and v.state not in (FILLED, REJECTED)):
                    self.show_order(v)
                self.working = v
                self.tell(self.desk, v)
            for c in ev.closed:
                self.tell(self.desk, c)
                k = closed_card(c)
                self.log(f"closed {c.symbol} ({c.horizon}): {k['title'].lower()}, {k['big'].lower()} after {usd(c.fees)} fees, cash {usd(c.cash)}. {c.reason}")
                if self.linked:
                    self.offer, self.pinned = None, k
                    if not self.streaming:
                        self.show(force=True)
            if self.checking or (self.working and self.working.state == UNKNOWN):
                self.reconcile()
            self._automatic()
        if self.offer and self.clock() > self.offer[3] + 3:
            self.renew()
        if self.linked and self.clock() - self.status_at >= STATUS_S:
            self.status()
            self.show()


def wrap(s: str, width: int = 25) -> list[str]:
    out = [""]
    for w in s.split():
        if len(out[-1]) + len(w) + 1 > width and out[-1]:
            out.append("")
        out[-1] = (out[-1] + " " + w).strip()
    return out[:3]



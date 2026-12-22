"""Adapter for this repository's trading program, Horizon Lab.

The engine stays in charge. Signals, sizes, limits, halts, stops, deadlines and extensions are decided by its unchanged code.
Only one door is added: when the engine is about to admit an entry, the adapter keeps the finished candidate and waits for
the owner. An approval passes that same candidate back to the engine's own admission. Exits never wait for anybody.

The records are the engine's own database, so `python -m horizonlab dashboard --db ...` and `audit` read them as usual.
Shipped here: a replay on the seeded synthetic market. It needs no account and no network.
"""
from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .desk import CENT, D, EXPIRED, FILLED, PARTIAL, PENDING, REJECTED, UNKNOWN, Closed, Events, Holding, LiveRefused, Offer, OrderView, Plan, Refused, usd

REPO = Path(__file__).resolve().parents[3]
if (REPO / "src" / "horizonlab").is_dir() and str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from horizonlab.config import INSTRUMENTS, Mode  # noqa: E402
from horizonlab.costs import compute_fee  # noqa: E402
from horizonlab.engine import LATENCY, REASON, Candidate, Engine, Scan  # noqa: E402
from horizonlab.models import OrderState  # noqa: E402
from horizonlab.util import epoch, from_epoch  # noqa: E402

STATE = {OrderState.PARTIALLY_FILLED: PARTIAL, OrderState.FILLED: FILLED, OrderState.REJECTED: REJECTED, OrderState.UNKNOWN: UNKNOWN,
         OrderState.CANCELED: EXPIRED, OrderState.EXPIRED: EXPIRED, OrderState.REPLACED: EXPIRED}
WHY = {"PROTECTIVE_STOP": "Protective stop", "TARGET_REACHED": "Target reached", "PLANNED_DEADLINE": "Planned end date", "REVISED_DEADLINE": "Extended end date", "THESIS_BROKEN": "Trade idea no longer holds"}
SHORT_WHY = {"REGIME_ABSTAIN": "Market fits no rule", "INSUFFICIENT_DATA": "Not enough history", "EDGE_BELOW_COST": "Gain would not pay fees", "BELOW_VENUE_MINIMUM": "Below broker minimum",
             "NO_TREND": "Trend is too weak", "NO_BREAKOUT": "No breakout", "NOT_STRETCHED": "Price is not stretched", "TREND_DOWN_LONG_ONLY": "Trend is down", "PRICE_AGAINST_TREND": "Price against the trend",
             "ALREADY_HOLDING": "Already held", "CAPITAL_OCCUPIED": "Money already in use", "DAILY_LOSS_HALT": "Halted: 5% daily loss", "DRAWDOWN_HALT": "Halted: 15% drawdown",
             "STALE_QUOTE": "Price is too old", "CONFLICTING_DIRECTION": "Opposite trade is open", "SWITCH_COOLDOWN": "Rule change cooldown", "NO_FORECAST": "No usable forecast"}


@dataclass(eq=False)
class Waiting:
    candidate: Candidate
    scan: Scan


class Gate:
    """Sits in front of Engine._admit of one engine object. The engine's source is not changed."""

    def __init__(self, eng: Engine):
        if eng.cfg.mode == Mode.LIVE:
            raise LiveRefused("Live trading is disabled in this release")
        self.eng, self.admit, self.waiting = eng, eng._admit, []
        eng._admit = self._hold

    def _hold(self, c: Candidate, sc: Scan) -> None:
        self.waiting = [w for w in self.waiting if (w.candidate.symbol, w.candidate.category) != (c.symbol, c.category)] + [Waiting(c, sc)]

    def prune(self) -> None:
        now = self.eng.now()
        for w in [w for w in self.waiting if now > w.scan.expires]:
            self.drop(w, "The owner did not approve inside the entry window.")

    def drop(self, w: Waiting, why: str) -> None:
        self.waiting.remove(w)
        self.eng.decide("SKIP", "NOT_APPROVED", why, sym=w.candidate.symbol, cat=w.candidate.category.value, strategy=w.candidate.signal.strategy, scheduled=w.scan.at)

    def problem(self, w: Waiting) -> str | None:
        """What may have changed since the engine made this candidate. The ledger checks money and limits once more on admission."""
        e, c = self.eng, w.candidate
        if w not in self.waiting or e.now() > w.scan.expires:
            return "The entry window closed"
        if len(e.open) and not self.room(w):
            return "Money already in use"
        if h := e.halted(w.scan.sleeve_id):
            return SHORT_WHY[h]
        if e.blocked:
            return "Account is under review"
        if not e.fresh(c.symbol) or not e.cal(c.symbol).is_open(e.now()):
            return "Price is too old"
        if any(t.symbol == c.symbol and (t.category == c.category.value or t.direction != c.signal.direction) for t in e.open.values()):
            return "Another trade is open"
        return None

    def room(self, w: Waiting) -> bool:
        settled, reserved, _ = self.eng.ledger.available(w.scan.sleeve_id)
        return settled - reserved >= w.candidate.cash

    def approve(self, w: Waiting, intent: str) -> None:
        if p := self.problem(w):
            raise Refused(p)
        e = self.eng
        before = len(e.trades)
        with e.store.tx():
            self.admit(w.candidate, w.scan)
            self.waiting.remove(w)
            admitted = len(e.trades) > before
            if admitted:
                tid = list(e.trades)[-1]
                oid = e.store.one("SELECT order_id FROM orders WHERE trade_id=? ORDER BY rowid LIMIT 1", (tid,))[0]
                e.ledger.event("OWNER_APPROVAL", e.now(), {"intent": intent, "order_id": oid, "via": "wick"}, sleeve=w.scan.sleeve_id, trade=tid, order=oid)
        if not admitted:                                 # the engine recorded its own reason
            raise Refused("Money already in use")


def eng_busy(eng: Engine) -> bool:
    """An order is on its way. The replay goes on until it is answered."""
    return any(t.status == "PLANNED" for t in eng.open.values())


class HorizonDesk:
    mode, name = "PAPER", "Horizon Lab replay"

    def __init__(self, eng: Engine, *, end: datetime, note: str, steps_s: float = 40, hold_s: float = 90, clock: Callable[[], float] = time.monotonic):
        self.eng, self.gate, self.end, self.note, self.clock = eng, Gate(eng), end, note, clock
        self.steps_s, self.hold_s = steps_s, hold_s
        self.paused, self.why = True, "START"
        self.last, self.started = clock(), False
        self.half: tuple[int, list] | None = None
        self.hold_until: float | None = None
        self.seen: dict[str, str] = {}
        self.done: set[str] = {t.trade_id for t in eng.trades.values() if t.status == "CLOSED"}
        self.intents: dict[str, str] = {}
        for r in eng.store.all("SELECT payload FROM journal WHERE run_id=? AND event_type='OWNER_APPROVAL'", (eng.run_id,)):
            p = json.loads(r[0])
            self.intents[p["intent"]] = p["order_id"]
        self.timeline = self._timeline()

    # --- time of the replay ---
    def _timeline(self):
        """The same steps as Engine.run, one at a time. A test compares both."""
        import numpy as np
        e, a, b = self.eng, epoch(self.eng.now()), epoch(self.end)
        times = [arr[(arr > a) & (arr <= b)] for d in e.data.values() for arr in (d.op, d.cl)]
        times += [np.array([x[0] for x in e._schedule], dtype=np.int64), np.arange((a // 86400 + 1) * 86400, b + 1, 86400, dtype=np.int64)]
        for te in np.unique(np.concatenate(times)).tolist():
            yield te, [(s, d.pos_close[te]) for s, d in e.data.items() if te in d.pos_close], [(s, d.pos_open[te]) for s, d in e.data.items() if te in d.pos_open]

    def advance(self) -> bool:
        """One step of Engine.run in two halves: prices and decisions first, then the next opening prices, where orders fill.
        The owner answers between the halves, so an approval gets the same fill as the engine's own entry."""
        e, half, self.half = self.eng, self.half, None
        if half is not None:
            with e.store.tx():
                e.step(from_epoch(half[0]) + LATENCY, [], half[1])      # one second later, so nothing that is due at t is due twice
                self.gate.prune()
            return True
        x = next(self.timeline, None)
        if x is None:
            return False
        with e.store.tx():
            if x[2]:
                e._expire = e._overdue = lambda: None                   # an order may still fill at the opening price that follows
            try:
                e.step(from_epoch(x[0]), x[1], [])
            finally:
                e.__dict__.pop("_expire", None)
                e.__dict__.pop("_overdue", None)
            self.gate.prune()
        self.half = (x[0], x[2]) if x[2] else None
        return True

    def tick(self) -> Events:
        now = self.clock()
        if not self.started:                                     # the replay begins with the first resume
            self.last = now
        n = int((now - self.last) * self.steps_s)
        if n:
            self.last = now
        for _ in range(min(n, 200)):
            if any(self.gate.problem(w) is None for w in self.gate.waiting) and not self.paused and not eng_busy(self.eng):   # time stands still while the owner decides
                if self.hold_until is None:
                    self.hold_until = now + self.hold_s
                if now < self.hold_until:
                    break
                for w in list(self.gate.waiting):
                    self.gate.drop(w, "The owner did not answer in time.")
            self.hold_until = None
            if not self.advance():
                break
        return self._events()

    def _events(self) -> Events:
        ev = Events()
        for intent in self.intents:
            v = self.find(intent)
            key = f"{v.state}/{v.filled}"
            if self.seen.get(intent) != key:
                if self.seen.get(intent) is not None or v.state != PENDING:
                    ev.orders.append(v)
                self.seen[intent] = key
        for t in list(self.eng.trades.values()):
            if t.status == "CLOSED" and t.trade_id not in self.done:
                self.done.add(t.trade_id)
                ext = f"Extended once to {t.active_deadline:%Y-%m-%d}" if t.extensions else ""
                ev.closed.append(Closed(t.symbol, t.category, t.direction, t.entry_price, t.exit_price, t.fees_usd, self.eng.trade_net(t.trade_id)[0],
                                        self.eng.value(t.sleeve_id)["cash"], WHY.get(t.exit_reason or "", t.exit_reason or ""), ext))
        return ev

    # --- offers ---
    def plans(self) -> list[Plan]:
        out, day = [], f"{self.eng.now():%Y-%m-%d}"
        for h in ("SHORT", "MID", "LONG"):
            ws = [w for w in self.gate.waiting if w.candidate.category.value == h and self.gate.problem(w) is None]
            for w in ws:
                c = w.candidate
                net = c.detail["economics"]["net_edge_usd"]
                out.append(Plan(h, c.symbol, True, "BUY" if c.signal.direction > 0 else "SELL SHORT", (f"Rule {c.signal.strategy}"[:26], f"FORECAST NET {usd(net, True)}" if net is not None else "", f"Replay {day}"), w))
            if ws:
                continue
            r = self.eng.store.one("SELECT symbol, reason_code FROM decisions WHERE run_id=? AND category=? AND action IN ('SKIP','ENTER') ORDER BY decision_id DESC LIMIT 1", (self.eng.run_id, h))
            why = SHORT_WHY.get(r["reason_code"], REASON.get(r["reason_code"], "The last plan is done")) if r else "First review still to come"
            out.append(Plan(h, "", False, "NO TRADE", (why[:26], f"Last looked at {r['symbol']}" if r else "", f"Replay {day}")))
        return out

    def ready(self) -> list[Plan]:
        return sorted((p for p in self.plans() if p.ready), key=lambda p: self.gate.waiting.index(p.ref))

    def offer(self, plan: Plan) -> Offer:
        if not plan.ready:
            raise Refused(plan.lines[0])
        w: Waiting = plan.ref
        if p := self.gate.problem(w):
            raise Refused(p)
        e, c = self.eng, w.candidate
        r, ins, side = e.broker.rules(c.symbol), INSTRUMENTS[c.symbol], "BUY" if c.signal.direction > 0 else "SELL"
        q = e.market.quote(c.symbol)
        px = q.ask if side == "BUY" else q.bid
        f = compute_fee(r, side, c.qty, px, e.now(), e.asset_usd(), e.cfg.costs.fee_mult if r.fee_schedule != "flat" else D(1))
        rate = e.rate(ins.quote)[0]
        fee = f.amount * (px * rate if f.asset == ins.base and ins.market != "fx" else e.rate(f.asset)[0])
        value = c.qty if ins.market == "fx" and ins.base == "USD" else c.qty * px * rate
        up = fee.quantize(CENT) if fee == fee.quantize(CENT) else (fee + CENT / 2).quantize(CENT)      # never show a small fee as nothing
        return Offer(side, c.symbol, c.qty, "MARKET", px, up, value + fee, True, c.category.value, w)

    def exit_offer(self, holding: Holding) -> Offer | None:
        return None                     # the engine sells by its own rules, which this adapter must not bend

    def current(self, o: Offer) -> bool:
        w: Waiting = o.ref
        q = self.eng.market.quote(o.symbol)
        return self.gate.problem(w) is None and (q.ask if o.side == "BUY" else q.bid) == o.price

    def submit(self, intent: str, o: Offer) -> None:
        if intent in self.intents:
            return
        if self.paused:
            raise Refused("New entries are paused")
        self.gate.approve(o.ref, intent)
        p = self.eng.store.one("SELECT payload FROM journal WHERE run_id=? AND event_type='OWNER_APPROVAL' ORDER BY seq DESC LIMIT 1", (self.eng.run_id,))
        self.intents[intent] = json.loads(p[0])["order_id"]

    def find(self, intent: str) -> OrderView | None:
        oid = self.intents.get(intent)
        o = self.eng.om._load(oid) if oid else None
        if o is None:
            return None
        fees = sum((D(json.loads(r[0])["fee_usd"]) for r in self.eng.store.all("SELECT detail FROM fills WHERE run_id=? AND order_id=?", (self.eng.run_id, oid))), D(0))
        return OrderView(intent, STATE.get(o.state, PENDING), o.side, o.symbol, o.qty, o.filled_qty, o.avg_price if o.filled_qty else D(0), fees, o.reason, o.purpose == "entry")

    def reconcile(self) -> bool:
        with self.eng.store.tx():
            self.eng.om.drain()
            if self.eng.om.uncertain():
                self.eng.om.reconcile()
        return not self.eng.om.uncertain()

    def set_paused(self, paused: bool, why: str) -> None:
        self.paused, self.why, self.hold_until = paused, why, None
        self.started = self.started or not paused

    def fresh(self) -> bool:
        return True                     # a replay has no feed that can stop. Each offer checks the age of its own quote

    def holdings(self) -> list[Holding]:
        out = []
        for t in self.eng.open.values():
            if t.status != "OPEN" or t.original_deadline is None:
                continue
            why = ""
            if t.extensions:
                r = self.eng.store.one("SELECT reason FROM extension_reviews WHERE run_id=? AND trade_id=? AND outcome='approved' ORDER BY rowid DESC LIMIT 1", (self.eng.run_id, t.trade_id))
                why = r["reason"] if r else "Extended by its rule"
            lot = self.eng.ledger.lots[t.trade_id]
            out.append(Holding(t.symbol, t.category, abs(lot.qty), t.entry_price, self.eng.trade_net(t.trade_id)[1], f"{t.active_deadline:%Y-%m-%d}", f"{t.original_deadline:%Y-%m-%d}", t.extensions > 0, why, t.trade_id))
        return out

    def cash(self) -> list[tuple[str, Decimal]]:
        return [(s.name, self.eng.value(k)["cash"]) for k, s in self.eng.ledger.sleeves.items()]

    def close(self) -> None:
        self.eng.store.close()


def open_replay(db: Path, *, log: Callable[[str], None] = print, **kw: Any) -> HorizonDesk:
    """A new replay run on the seeded synthetic market, with $10 for each of three instruments. Takes about 10 seconds."""
    from horizonlab.demo import END, HISTORY, SEED, START, demo_data
    from horizonlab.config import CostConfig, RunConfig
    from horizonlab.db import Store
    from horizonlab.runner import build_engine, make_book
    symbols = ("SPY", "EUR_USD", "BTC/USDT")
    log("Preparing the synthetic market")
    cfg = RunConfig(label="Wick: owner approves each entry, synthetic market", mode=Mode.OFFLINE, symbols=symbols, synthetic=True, seed=SEED, costs=CostConfig(partial_fill_every=6))
    data = demo_data(symbols=symbols)
    book = make_book("wick-book", data, cfg, HISTORY, END, kind="synthetic replay")
    store = Store(db, Mode.OFFLINE.value, fast=True)
    run_id = f"wick-{datetime.now():%Y%m%d-%H%M%S}"
    eng = build_engine(store, cfg, run_id, data, book, START, END)
    log(f"Run {run_id} in {db}")
    return HorizonDesk(eng, end=END, note="Synthetic market from Horizon Lab. Pretend money.", **kw)

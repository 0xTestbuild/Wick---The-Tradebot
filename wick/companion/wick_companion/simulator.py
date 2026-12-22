"""A small broker and a small ledger with invented prices, for trying Wick without an account.

Broker and ledger are two databases on purpose. The ledger learns about fills only from the broker's reports, as with a real
one, so a lost reply, a restart or a pulled cable can be tested for what it does to the records.
"""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .desk import (D, EXPIRED, FILLED, OPEN_STATES, PARTIAL, PENDING, REJECTED, UNKNOWN, Closed, Events, Holding, Offer, OrderView, Plan, Refused, num, usd)

FEE = D("0.10")
BUDGET = D("10.00")
STOP = D("0.95")                # a protective sale starts when the price is 5% below the entry
STALE_S = 5.0


class LostReply(RuntimeError):
    """The request was sent and no answer came back. The order may or may not exist at the broker."""


@dataclass
class Market:
    """Invented prices. Each asset walks its list, one step per move, then stays there."""
    paths: dict[str, list[str]] = field(default_factory=lambda: {
        "ACME": ["9.90", "9.91", "9.93", "9.95"], "BOLT": ["19.00", "19.20", "19.10", "19.90"], "CEDAR": ["47.00", "46.80", "47.10", "49.00"]})
    at: dict[str, int] = field(default_factory=dict)
    fixed: dict[str, Decimal] = field(default_factory=dict)
    frozen: bool = False        # True simulates a feed that stopped

    def price(self, s: str) -> Decimal:
        if s in self.fixed:
            return self.fixed[s]
        p = self.paths[s]
        return D(p[min(self.at.get(s, 0), len(p) - 1)])

    def move(self, s: str) -> None:
        self.at[s] = self.at.get(s, 0) + 1


def connect(path: Path | str) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA synchronous=FULL")
    return c


class SimBroker:
    """Accepts each client order id once. Reports are numbered, so a reader can ask for everything after a given number."""

    def __init__(self, path: Path | str, market: Market, *, fill_after_s: float = 1.2, clock: Callable[[], float] = time.monotonic,
                 fee: Callable[[str, Decimal, Decimal], Decimal] = lambda symbol, qty, price: FEE, fill: Callable[[sqlite3.Row], Decimal | str | None] | None = None):
        """fee gives the whole fee of an order. fill gives the price now, None to wait, or the reason to refuse."""
        self.fee, self.fill = fee, fill or (lambda o: D(o["price"]))
        self.db, self.market, self.fill_after_s, self.clock = connect(path), market, fill_after_s, clock
        self.db.execute("CREATE TABLE IF NOT EXISTS orders(client_id TEXT PRIMARY KEY, side TEXT, symbol TEXT, qty TEXT, price TEXT, state TEXT, filled TEXT, reason TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS reports(n INTEGER PRIMARY KEY AUTOINCREMENT, exec_id TEXT UNIQUE, client_id TEXT, kind TEXT, qty TEXT, price TEXT, fee TEXT, reason TEXT)")
        self.next: dict[str, float] = {r[0]: 0.0 for r in self.db.execute("SELECT client_id FROM orders WHERE state IN ('PENDING','PARTIAL')")}
        self.fault = ""         # one shot: reject, partial, lost_reply (order arrived), lost_request (order did not arrive)
        self.submissions = 0

    def submit(self, client_id: str, side: str, symbol: str, qty: Decimal, price: Decimal) -> None:
        fault, self.fault = self.fault, ""
        self.submissions += 1
        if fault == "lost_request":
            raise LostReply("no answer")
        if self.db.execute("SELECT 1 FROM orders WHERE client_id=?", (client_id,)).fetchone():
            return              # the broker already has this id: nothing new happens
        with self.db:
            self.db.execute("BEGIN")
            self.db.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,'0',?)", (client_id, side, symbol, str(qty), str(price), PENDING, fault))
        if fault == "reject":
            self._report(client_id, REJECTED, reason="Broker refused: test")
            return
        self.next[client_id] = self.clock() + self.fill_after_s
        if fault == "lost_reply":
            raise LostReply("no answer")

    def _report(self, client_id: str, kind: str, qty: Decimal = D(0), price: Decimal = D(0), fee: Decimal = D(0), reason: str = "") -> None:
        n = self.db.execute("SELECT COUNT(*) FROM reports WHERE client_id=?", (client_id,)).fetchone()[0]
        o = self.db.execute("SELECT * FROM orders WHERE client_id=?", (client_id,)).fetchone()
        filled = D(o["filled"]) + qty
        with self.db:
            self.db.execute("BEGIN")
            self.db.execute("INSERT INTO reports(exec_id,client_id,kind,qty,price,fee,reason) VALUES(?,?,?,?,?,?,?)", (f"{client_id}/{n + 1}", client_id, kind, str(qty), str(price), str(fee), reason))
            self.db.execute("UPDATE orders SET state=?, filled=? WHERE client_id=?", (kind, str(filled), client_id))

    def work(self) -> None:
        """Fill what is due. This goes on whether or not anybody is connected."""
        for cid, due in list(self.next.items()):
            if self.clock() < due:
                continue
            o = self.db.execute("SELECT * FROM orders WHERE client_id=?", (cid,)).fetchone()
            qty, done = D(o["qty"]), D(o["filled"])
            price = self.fill(o)
            if price is None:
                continue
            if isinstance(price, str):
                self._report(cid, REJECTED, reason=price)
                del self.next[cid]
                continue
            whole = self.fee(o["symbol"], qty, price)
            if o["reason"] == "partial" and done == 0:
                self._report(cid, PARTIAL, (qty * D("0.4")).quantize(D("0.001")), price, whole * D("0.4"))
                self.next[cid] = self.clock() + 2 * self.fill_after_s
                continue
            fee = whole - sum((D(r[0]) for r in self.db.execute("SELECT fee FROM reports WHERE client_id=?", (cid,))), D(0))
            self._report(cid, FILLED, qty - done, price, max(fee, D(0)))
            del self.next[cid]

    def reports(self, after: int) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM reports WHERE n>? ORDER BY n", (after,)).fetchall()

    def lookup(self, client_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM orders WHERE client_id=?", (client_id,)).fetchone()


@dataclass
class _Lot:
    symbol: str
    horizon: str
    qty: Decimal
    cost: Decimal
    fees: Decimal


class SimDesk:
    mode, name = "PAPER", "Wick simulator"
    note = "Invented prices and pretend money."
    PLAN = {"SHORT": ("ACME", D(1), "1 day", "2026-01-06"), "MID": ("BOLT", D("0.5"), "1 month", "2026-02-05"), "LONG": ("CEDAR", D("0.2"), "1 year", "2027-01-05")}

    def __init__(self, home: Path | str = ":memory:", *, market: Market | None = None, broker: SimBroker | None = None, step_s: float = 2.0,
                 clock: Callable[[], float] = time.monotonic, fill_after_s: float = 1.2):
        mem = str(home) == ":memory:"
        self.clock, self.step_s = clock, step_s
        self.market = market or Market()
        self.broker = broker or SimBroker(home if mem else Path(home) / "sim-broker.sqlite", self.market, clock=clock, fill_after_s=fill_after_s)
        self.db = connect(home if mem else Path(home) / "sim-ledger.sqlite")
        self.db.execute("CREATE TABLE IF NOT EXISTS intents(intent TEXT PRIMARY KEY, side TEXT, symbol TEXT, horizon TEXT, qty TEXT, price TEXT, opens INT, state TEXT, filled TEXT, reason TEXT, protective INT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS entries(n INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT UNIQUE, intent TEXT, symbol TEXT, kind TEXT, amount TEXT, qty TEXT, price TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS seen(one INT PRIMARY KEY CHECK(one=1), n INT)")
        self.db.execute("INSERT OR IGNORE INTO seen VALUES(1,0)")
        for s, *_ in self.PLAN.values():
            self.db.execute("INSERT OR IGNORE INTO entries(ref,symbol,kind,amount,qty,price) VALUES(?,?,?,?,'0','0')", (f"fund:{s}", s, "funding", str(BUDGET)))
        self.paused, self.why = True, "start"
        self.heard = self.moved = clock()
        self.extended: set[str] = set()
        self.out = Events()

    # --- records ---
    def balance(self, symbol: str) -> Decimal:
        return sum((D(r[0]) for r in self.db.execute("SELECT amount FROM entries WHERE symbol=?", (symbol,))), D(0))

    def cash(self) -> list[tuple[str, Decimal]]:
        return [(s, self.balance(s)) for s, *_ in self.PLAN.values()]

    def horizon(self, symbol: str) -> str:
        return next(h for h, p in self.PLAN.items() if p[0] == symbol)

    def lot(self, symbol: str) -> _Lot | None:
        """What is held now, from the entries since the position was last flat."""
        qty = cost = fees = D(0)
        horizon = self.horizon(symbol)
        for r in self.db.execute("SELECT * FROM entries WHERE symbol=? ORDER BY n", (symbol,)):
            if r["kind"] == "buy":
                qty += D(r["qty"])
                cost += -D(r["amount"])
            elif r["kind"] == "sell":
                q = D(r["qty"])
                cost -= cost * q / qty
                qty -= q
            elif r["kind"] == "fee":
                fees += -D(r["amount"])
        if qty <= 0:
            return None
        return _Lot(symbol, horizon, qty, cost, fees)

    def busy(self, symbol: str) -> bool:
        return self.db.execute(f"SELECT 1 FROM intents WHERE symbol=? AND state IN ({','.join('?' * len(OPEN_STATES))})", (symbol, *OPEN_STATES)).fetchone() is not None

    def fresh(self) -> bool:
        return self.clock() - self.heard <= STALE_S

    # --- offers ---
    def plans(self) -> list[Plan]:
        out = []
        for h, (s, qty, hold, _) in self.PLAN.items():
            price = self.market.price(s)
            if self.lot(s) or self.busy(s):
                out.append(Plan(h, s, False, "ALREADY HELD", (f"One {h} trade in {s}", "is open or on its way.")))
            elif self.balance(s) < price * qty + FEE:
                out.append(Plan(h, s, False, "NOT ENOUGH CASH", (f"{s} has {usd(self.balance(s))}.", f"Needs {usd(price * qty + FEE)}.")))
            else:
                out.append(Plan(h, s, True, f"BUY {num(qty)}", (f"Now {usd(price)}. Hold {hold}", "Invented demo price"), s))
        return out

    def ready(self) -> list[Plan]:
        return [p for p in self.plans() if p.ready]

    def offer(self, plan: Plan) -> Offer:
        if not plan.ready:
            raise Refused(plan.headline)
        qty, price = self.PLAN[plan.horizon][1], self.market.price(plan.symbol)
        return Offer("BUY", plan.symbol, qty, "MARKET", price, FEE, price * qty + FEE, True, plan.horizon)

    def exit_offer(self, h: Holding) -> Offer | None:
        lot = self.lot(h.symbol)
        if lot is None or self.busy(h.symbol):
            return None
        price = self.market.price(h.symbol)
        return Offer("SELL", h.symbol, lot.qty, "MARKET", price, FEE, price * lot.qty - FEE, False, lot.horizon)

    def current(self, o: Offer) -> bool:
        """The offer still describes what would be sent."""
        return self.fresh() and self.market.price(o.symbol) == o.price

    def check(self, o: Offer) -> None:
        if not self.fresh():
            raise Refused("Prices are stale")
        if self.busy(o.symbol):
            raise Refused("An order is still open")
        if o.opens:
            if self.paused:
                raise Refused("New entries are paused")
            if self.lot(o.symbol):
                raise Refused("Already held")
            if o.total > BUDGET or o.total > self.balance(o.symbol):
                raise Refused("Above the $10 limit")
        elif (lot := self.lot(o.symbol)) is None or o.qty > lot.qty:
            raise Refused("Nothing to sell")

    # --- orders ---
    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        """Write the intent first, then send it. The same intent is never sent twice."""
        if self.find(intent):
            return
        if not protective:
            self.check(o)
        self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,'0','',?)", (intent, o.side, o.symbol, o.horizon, str(o.qty), str(o.price), int(o.opens), PENDING, int(protective)))
        try:
            self.broker.submit(intent, o.side, o.symbol, o.qty, o.price)
        except LostReply:
            self._state(intent, UNKNOWN, "No reply yet")
        self._note(intent)

    def _state(self, intent: str, state: str, reason: str = "") -> None:
        self.db.execute("UPDATE intents SET state=?, reason=? WHERE intent=?", (state, reason, intent))

    def _note(self, intent: str) -> None:
        self.out.orders.append(self.find(intent))

    def find(self, intent: str) -> OrderView | None:
        r = self.db.execute("SELECT * FROM intents WHERE intent=?", (intent,)).fetchone()
        if r is None:
            return None
        fee = -sum((D(x[0]) for x in self.db.execute("SELECT amount FROM entries WHERE intent=? AND kind='fee'", (intent,))), D(0))
        return OrderView(intent, r["state"], r["side"], r["symbol"], D(r["qty"]), D(r["filled"]), D(r["price"]), fee, r["reason"], bool(r["opens"]))

    def _book(self) -> None:
        """Take over the broker's reports. The report number and its entries are stored in one step, so nothing is booked twice or skipped."""
        for r in self.broker.reports(self.db.execute("SELECT n FROM seen").fetchone()[0]):
            i = self.db.execute("SELECT * FROM intents WHERE intent=?", (r["client_id"],)).fetchone()
            before = self.lot(i["symbol"]) if i else None
            self.db.execute("BEGIN")
            try:
                if i is not None:
                    q, p, f = D(r["qty"]), D(r["price"]), D(r["fee"])
                    if q:
                        buy = i["side"] == "BUY"
                        self.db.execute("INSERT INTO entries(ref,intent,symbol,kind,amount,qty,price) VALUES(?,?,?,?,?,?,?)",
                                        (r["exec_id"], r["client_id"], i["symbol"], "buy" if buy else "sell", str(-q * p if buy else q * p), str(q), str(p)))
                        if f:
                            self.db.execute("INSERT INTO entries(ref,intent,symbol,kind,amount,qty,price) VALUES(?,?,?,'fee',?,'0','0')", (r["exec_id"] + "/fee", r["client_id"], i["symbol"], str(-f)))
                    self.db.execute("UPDATE intents SET state=?, filled=?, reason=? WHERE intent=?", (r["kind"], str(D(i["filled"]) + q), r["reason"], r["client_id"]))
                self.db.execute("UPDATE seen SET n=?", (r["n"],))
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            if i is not None:
                self._note(r["client_id"])
                if i["side"] == "SELL" and r["kind"] == FILLED and self.lot(i["symbol"]) is None:
                    self._closed(i["symbol"], before.horizon if before else i["horizon"], bool(i["protective"]))

    def _closed(self, symbol: str, horizon: str, protective: bool) -> None:
        rows = self.db.execute("SELECT * FROM entries WHERE symbol=? AND kind!='funding' ORDER BY n", (symbol,)).fetchall()
        start, held = 0, D(0)
        for k, r in enumerate(rows):                # the last round trip starts where the position was flat before
            if r["kind"] == "buy":
                start, held = (k if held == 0 else start), held + D(r["qty"])
            elif r["kind"] == "sell":
                held -= D(r["qty"])
        trip = rows[start:]
        avg = lambda kind: sum(abs(D(r["amount"])) for r in trip if r["kind"] == kind) / sum(D(r["qty"]) for r in trip if r["kind"] == kind)      # noqa: E731
        fees = -sum((D(r["amount"]) for r in trip if r["kind"] == "fee"), D(0))
        self.out.closed.append(Closed(symbol, horizon, 1, avg("buy"), avg("sell"), fees, sum((D(r["amount"]) for r in trip), D(0)), self.balance(symbol),
                                      "Protective stop" if protective else "Your approval", "Extended once" if symbol in self.extended else ""))
        self.extended.discard(symbol)

    def reconcile(self) -> bool:
        """Compare every unfinished intent with the broker. True when nothing is uncertain any more."""
        self._book()
        for r in self.db.execute(f"SELECT * FROM intents WHERE state IN ({','.join('?' * len(OPEN_STATES))})", OPEN_STATES).fetchall():
            o = self.broker.lookup(r["intent"])
            if o is None:
                self._state(r["intent"], EXPIRED, "Broker never got it")
            elif r["state"] == UNKNOWN:
                self._state(r["intent"], o["state"], "")
            else:
                continue
            self._note(r["intent"])
        return self.db.execute("SELECT 1 FROM intents WHERE state=?", (UNKNOWN,)).fetchone() is None

    # --- time ---
    def set_paused(self, paused: bool, why: str) -> None:
        self.paused, self.why = paused, why

    def holdings(self) -> list[Holding]:
        out = []
        for h, (s, _, _, due) in self.PLAN.items():
            if (lot := self.lot(s)) is None:
                continue
            est = self.market.price(s) * lot.qty - FEE + self.balance(s) - BUDGET - self._before(s)
            ext = s in self.extended
            out.append(Holding(s, lot.horizon, lot.qty, lot.cost / lot.qty, est, "2026-02-12" if ext else due, due, ext, "Scripted demo: forecast still up" if ext else ""))
        return out

    def _before(self, symbol: str) -> Decimal:
        """Result of earlier finished trades in this allocation, so it is not counted in the open one."""
        done = held = run = D(0)
        for r in self.db.execute("SELECT * FROM entries WHERE symbol=? AND kind!='funding' ORDER BY n", (symbol,)):
            held += D(r["qty"]) if r["kind"] == "buy" else -D(r["qty"])
            run += D(r["amount"])
            if held == 0 and r["kind"] == "fee":
                done = run
        return done

    def tick(self) -> Events:
        now = self.clock()
        if not self.market.frozen:
            self.heard = now
        self.broker.work()
        self._book()
        if not self.market.frozen:
            step = now - self.moved >= self.step_s
            if step:
                self.moved = now
            for h, (s, *_) in self.PLAN.items():
                lot = self.lot(s)
                if lot is None or self.busy(s):
                    continue
                if self.market.price(s) <= lot.cost / lot.qty * STOP:        # protective exit: works while paused and without a robot
                    n = self.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0]
                    self.submit(f"stop-{s}-{n}", Offer("SELL", s, lot.qty, "MARKET", self.market.price(s), FEE, D(0), False, h), protective=True)
                elif step:
                    self.market.move(s)
                    if h == "MID" and self.market.at.get(s) == 2:
                        self.extended.add(s)
        out, self.out = self.out, Events()
        return out

    def close(self) -> None:
        self.db.close()
        self.broker.db.close()

"""The practice account: real market prices, pretend money.

It uses the simulator's broker and ledger, so an order is booked only from the broker's report and never twice. New trades follow
the bot's rule, the risk level and the AI check. Exits (stop, broken rule, planned end) need nobody and go on while paused.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from decimal import ROUND_UP, Decimal
from pathlib import Path
from typing import Any

from . import pace, rules
from .bots import Bot, kind
from .desk import CENT, FILLED, D, Closed, Events, Holding, Offer, Plan, Refused, money, usd
from .feeds import OFF, SOON, SOURCES, Feeds, waits
from .forecast import Check, check
from .record import Record, past
from .risk import level, size
from .simulator import SimBroker, SimDesk, connect

FEE_RATE = {"crypto": D("0.0025"), "stock": D(0), "fx": D(0)}          # assumed fees, shown in the app
HALF_SPREAD = {"fx": D("0.0001"), "crypto": D("0.0005")}                # the ECB and CoinLore give one price, so buying and selling get an assumed gap
STEP = {"crypto": D("0.000001"), "stock": D("0.001"), "fx": D(1)}
MIN_ORDER = D(1)
SLIP = D("0.005")                                                       # an entry that moved further than this is refused
ASSUMED = {"crypto": "Fee 0.25% per order and a gap of 0.1% between buying and selling, assumed", "stock": "No commission, assumed", "fx": "Gap of 0.02% between buying and selling, assumed"}


class PracticeDesk(SimDesk):
    mode, name = "PAPER", "Practice account"
    note = "Real market prices, pretend money."

    def __init__(self, home: Path | str, bot: Bot, feeds: Feeds, *, budget: Decimal = D(1000), risk: str = "balanced", ai_veto: bool = False,
                 clock: Callable[[], float] = pace.now, fill_after_s: float = 1.2, broker: Any = None):
        mem = str(home) == ":memory:"
        self.bot, self.feeds, self.risk, self.ai_veto = bot, feeds, risk, ai_veto
        self.clock = clock
        self.broker = broker or SimBroker(home if mem else Path(home) / "broker.sqlite", None, clock=clock, fill_after_s=fill_after_s, fee=self.fee, fill=self.fill)
        self.db = connect(home if mem else Path(home) / "ledger.sqlite")
        for t in ("intents(intent TEXT PRIMARY KEY, side TEXT, symbol TEXT, horizon TEXT, qty TEXT, price TEXT, opens INT, state TEXT, filled TEXT, reason TEXT, protective INT)",
                  "entries(n INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT UNIQUE, intent TEXT, symbol TEXT, kind TEXT, amount TEXT, qty TEXT, price TEXT)",
                  "seen(one INT PRIMARY KEY CHECK(one=1), n INT)", "reasons(intent TEXT PRIMARY KEY, at TEXT, body TEXT)", "finished(n INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT)",
                  "kv(k TEXT PRIMARY KEY, v TEXT)", "value(at TEXT PRIMARY KEY, usd TEXT)"):
            self.db.execute("CREATE TABLE IF NOT EXISTS " + t)
        self.db.execute("INSERT OR IGNORE INTO seen VALUES(1,0)")
        self.db.execute("INSERT OR IGNORE INTO entries(ref,symbol,kind,amount,qty,price) VALUES('fund','','funding',?,'0','0')", (str(budget),))
        self.paused, self.why = True, "START"
        self.extended: set[str] = set()
        self.out = Events()
        self._next = self._point = 0.0
        self._seen: dict[str, tuple[Any, ...]] = {}
        self._study: dict[str, tuple[rules.Idea, Check, float]] = {}
        self._past: dict[str, tuple[tuple[Any, ...], Record]] = {}

    # --- small records ---
    def get(self, k: str) -> str | None:
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return r[0] if r else None

    def put(self, k: str, v: str) -> None:
        self.db.execute("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    def reason(self, intent: str) -> dict[str, Any]:
        r = self.db.execute("SELECT body FROM reasons WHERE intent=?", (intent,)).fetchone()
        return json.loads(r[0]) if r else {}

    def note_reason(self, intent: str, body: dict[str, Any]) -> None:
        self.db.execute("INSERT OR REPLACE INTO reasons VALUES(?,?,?)", (intent, self.feeds.now().isoformat(timespec="seconds"), json.dumps(body)))

    @property
    def budget(self) -> Decimal:
        return D(self.db.execute("SELECT amount FROM entries WHERE kind='funding'").fetchone()[0])

    def balance(self, symbol: str = "") -> Decimal:
        return sum((D(r[0]) for r in self.db.execute("SELECT amount FROM entries")), D(0))

    def cash(self) -> list[tuple[str, Decimal]]:
        v = self.equity()
        return [("Free", self.balance()), *([("Value", v)] if v is not None else [])]

    def horizon(self, symbol: str) -> str:
        return self.bot.horizon

    # --- prices and costs ---
    def side_price(self, symbol: str, side: str) -> Decimal | None:
        q = self.feeds.quotes.get(symbol)
        if q is None:
            return None
        if g := HALF_SPREAD.get(kind(symbol)):
            p = q.mid * (1 + g if side == "BUY" else 1 - g)
            return p.quantize(D("0.00001")) if kind(symbol) == "fx" else D(f"{p:.10g}")
        return q.ask if side == "BUY" else q.bid

    def rate(self, symbol: str) -> Decimal:
        """The fee of one order, as a part of its value."""
        return FEE_RATE[kind(symbol)]

    def step(self, symbol: str) -> Decimal:
        return STEP[kind(symbol)]

    def assumed(self, symbol: str) -> str:
        return ASSUMED[kind(symbol)]

    def least(self, symbol: str) -> Decimal:
        return MIN_ORDER

    def source(self, symbol: str) -> dict[str, str]:
        """Where the price comes from."""
        return SOURCES[kind(symbol)]

    def fee(self, symbol: str, qty: Decimal, price: Decimal) -> Decimal:
        return (qty * price * self.rate(symbol)).quantize(D("0.0001"), ROUND_UP)

    def fill(self, o: Any) -> Decimal | str | None:
        if self.feeds.why_not(o["symbol"]):
            return None
        p = self.side_price(o["symbol"], o["side"])
        if o["side"] == "BUY" and abs(p / D(o["price"]) - 1) > SLIP:
            return "The price moved too far"
        return p

    def cost(self, symbol: str) -> float:
        """Buying and selling once, as a part of the price."""
        b, s = self.side_price(symbol, "BUY"), self.side_price(symbol, "SELL")
        gap = (b - s) / b if b and s else D(0)
        return float(gap + 2 * self.rate(symbol))

    def equity(self) -> Decimal | None:
        """Cash plus what is held at the price it could be sold for. None while a price is missing."""
        v = self.balance()
        for s in self.held():
            p = self.side_price(s, "SELL")
            if p is None:
                return None
            v += self.lot(s).qty * p
        return v

    def held(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT symbol FROM entries WHERE kind IN ('buy','sell') GROUP BY symbol ORDER BY MIN(n)") if self.lot(r[0])]

    # --- what the rule and the AI say ---
    def today(self) -> str:
        return f"{self.feeds.now():%Y-%m-%d}"

    def ruled(self, symbol: str) -> rules.Bars | None:
        """The bars that the bot's rules look at."""
        return {"4h": self.feeds.four, "1h": self.feeds.hours}.get(self.bot.at(symbol).size, self.feeds.bars).get(symbol)

    def bar_of(self, symbol: str, at: str) -> str:
        """The bar in which a moment lies. at is an ISO time in UTC."""
        n = {"4h": 4, "1h": 1}.get(self.bot.at(symbol).size)
        return f"{at[:11]}{int(at[11:13]) // n * n:02}:00" if n else at[:10]

    def lacking(self, symbol: str) -> str:
        """What is missing before the rule can look at this market."""
        if waits(self.bot, symbol):
            return SOON
        if self.bot.at(symbol).size == "1h" and self.ruled(symbol) is None:
            return "Connect your OANDA account, practice or real, to trade currencies"
        return "Reading price history"

    def study(self, symbol: str) -> tuple[rules.Idea, Check, float] | None:
        b, z = self.feeds.bars.get(symbol), self.ruled(symbol)
        if b is None or z is None:
            return None
        cost = self.cost(symbol)
        tag = (id(b), id(z), round(cost, 4))
        if self._seen.get(symbol) != tag:
            old = self._study.get(symbol)
            ai = old[1] if old and self._seen[symbol][0] == id(b) else check(b.c)
            self._study[symbol] = (rules.look(self.bot.at(symbol), z), ai, cost)
            self._seen[symbol] = tag
        return self._study[symbol]

    def record(self, symbol: str) -> Record:
        """What this rule did on this market before, for "how sure"."""
        b = self.ruled(symbol)
        if b is None:
            return Record()
        cost = round(self.cost(symbol), 3 if kind(symbol) == "crypto" else 4)
        tag = (id(b), cost)
        if symbol not in self._past or self._past[symbol][0] != tag:
            self._past[symbol] = (tag, past(self.bot.at(symbol), b, cost))
        return self._past[symbol][1]

    def advice(self, symbol: str) -> tuple[str, str]:
        """The bottom line for one market and why: BUY NOW, HOLD, SELL, WAIT or PAUSE. It repeats what the rules decided and decides nothing itself.
        The owner's own pause does not change the word."""
        if self.lot(symbol):
            if self.db.execute("SELECT 1 FROM intents WHERE symbol=? AND side='SELL' AND state IN ('PENDING','PARTIAL','UNKNOWN')", (symbol,)).fetchone():
                return "SELL", "The sale is on its way"
            if w := self.exit_reason(symbol)[0]:
                return "SELL", w
            if w := self.feeds.why_not(symbol):
                return "HOLD", w + ". The stop is not watched until a new price arrives"
            own = self.entry(symbol)[1].get("own")
            if not own and self.ruled(symbol) is None and waits(self.bot, symbol):
                return "HOLD", "Its stop is watched. Its rule waits until its prices are back"
            return "HOLD", "Your own pick. Its stop and planned end are watched" if own else "The reason for this trade still holds"
        if w := self.halt():
            return "PAUSE", w
        if w := self.feeds.why_not(symbol):
            return ("WAIT" if "closed" in w else "PAUSE"), w
        if (x := self.study(symbol)) is None:
            return ("PAUSE" if waits(self.bot, symbol) else "WAIT"), self.lacking(symbol)
        if not x[0].buy:
            return "WAIT", x[0].why
        if w := self.block(symbol):
            return "WAIT", w
        return ("BUY NOW", x[0].why) if self.amount(symbol) else ("WAIT", "Too small for this money")

    def halt(self) -> str:
        """Why the loss limits stop new trades, or an empty text."""
        if (t := self.get("halted_until")) and self.feeds.now().isoformat() < t:
            return "Daily loss limit reached"
        return "Fall limit reached" if self.get("fallen") else ""

    def block(self, symbol: str, own: bool = False) -> str:
        """Everything that may speak against a new trade now, besides the rule itself."""
        if self.lot(symbol):
            return "Already held"
        if self.busy(symbol):
            return "An order is on its way"
        if w := self.halt():
            return w
        if w := self.feeds.why_not(symbol):
            return w
        if (x := self.study(symbol)) is None:
            return self.lacking(symbol)
        if not own and (at := self.get("sold " + symbol)) and self.ruled(symbol).day[-1] < self.bar_of(symbol, at):
            return "Just sold, waits for a new bar"
        if self.ai_veto and not own and x[1].vetoes(x[2]):
            return "The AI check said no"
        return ""

    def amount(self, symbol: str, stop: float | None = None) -> Decimal:
        eq, p = self.equity(), self.side_price(symbol, "BUY")
        if eq is None or p is None:
            return D(0)
        lv = level(self.risk)
        q = size(replace(lv, position=lv.position * D(str(self.bot.part))), eq, self.free(), p, D(str(stop if stop is not None else self.study(symbol)[0].stop)), self.rate(symbol), self.step(symbol))
        return q if q * p >= self.least(symbol) else D(0)

    def free(self) -> Decimal:
        """Cash that no open buy order has claimed."""
        rows = self.db.execute("SELECT qty, filled, price FROM intents WHERE side='BUY' AND state IN ('PENDING','PARTIAL','UNKNOWN')")
        return self.balance() - sum(((D(r[0]) - D(r[1])) * D(r[2]) * (1 + SLIP) * D("1.0025") for r in rows), D(0))

    # --- the Desk interface ---
    def fresh(self) -> bool:
        """Stale only when none of the bot's markets has a usable price although it should be open."""
        bad = [self.feeds.why_not(s) for s in self.bot.symbols if kind(s) not in OFF]
        return not bad or not all(w and "closed" not in w for w in bad)

    def plans(self) -> list[Plan]:
        out = []
        for s in self.bot.symbols:
            word, why = self.advice(s)
            if word == "BUY NOW":
                r = self.record(s)
                out.append(Plan(self.bot.horizon, s, True, f"{word} {usd(self.amount(s) * self.side_price(s, 'BUY'))}", (why, f"SURE: {r.sure.upper()}, {r.gained} OF {r.trades} WON"), s))
            else:
                out.append(Plan(self.bot.horizon, s, False, word, (why,)))
        return out

    def offer(self, plan: Plan) -> Offer:
        if not plan.ready:
            raise Refused(plan.lines[0])
        s = plan.symbol
        q, p = self.amount(s), self.side_price(s, "BUY")
        if not q:
            raise Refused("Too small for this money")
        f = self.fee(s, q, p)
        idea, ai, _ = self.study(s)
        return Offer("BUY", s, q, "MARKET", p, f.quantize(CENT, ROUND_UP), q * p + f, True, plan.horizon,
                     {"why": idea.why, "text": idea.text, "stop": idea.stop, "rule": idea.rule, "risk": self.risk, "ai": ai.forecast, "source": kind(s)})

    def own_pick(self, symbol: str) -> Offer:
        """A practice trade that the owner chose, not the bot. Same risk limits and stop. The AI check is shown but does not block it."""
        x = self.study(symbol)
        if symbol not in self.bot.symbols or x is None:
            raise Refused(self.feeds.why_not(symbol) or self.lacking(symbol))
        if w := self.block(symbol, own=True):
            raise Refused(w)
        stop, p = 3 * float(rules.wilder(rules.true_range(self.feeds.bars[symbol]), 14)[-1]), self.side_price(symbol, "BUY")
        if not (q := self.amount(symbol, stop)):
            raise Refused("Too small for this money")
        f = self.fee(symbol, q, p)
        return Offer("BUY", symbol, q, "MARKET", p, f.quantize(CENT, ROUND_UP), q * p + f, True, self.bot.horizon,
                     {"why": "Your own pick", "text": f"You chose this trade. {self.bot.name}'s rule: {x[0].why[0].lower() + x[0].why[1:]}.", "stop": stop, "risk": self.risk, "ai": x[1].forecast, "source": kind(symbol), "own": True})

    def exit_offer(self, h: Holding) -> Offer | None:
        lot, p = self.lot(h.symbol), self.side_price(h.symbol, "SELL")
        if lot is None or self.busy(h.symbol) or self.feeds.why_not(h.symbol):
            return None
        f = self.fee(h.symbol, lot.qty, p)
        return Offer("SELL", h.symbol, lot.qty, "MARKET", p, f.quantize(CENT, ROUND_UP), lot.qty * p - f, False, lot.horizon, {"why": "Your approval"})

    def current(self, o: Offer) -> bool:
        """Live prices move all the time. The approved amount stays the same, and the price may differ by at most 0.5%."""
        p = self.side_price(o.symbol, o.side)
        return not self.feeds.why_not(o.symbol) and p is not None and abs(p / o.price - 1) <= SLIP

    def check(self, o: Offer) -> None:
        if self.busy(o.symbol):
            raise Refused("An order is still open")
        if o.opens:
            if self.paused:
                raise Refused("New entries are paused")
            if w := self.block(o.symbol, own=bool(o.ref.get("own"))):
                raise Refused(w)
            if o.total > self.free() or o.qty > self.amount(o.symbol, o.ref["stop"]) * (1 + SLIP):
                raise Refused("Above your risk limits")
        elif (lot := self.lot(o.symbol)) is None or o.qty > lot.qty:
            raise Refused("Nothing to sell")

    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        if self.find(intent):
            return
        if not protective:
            self.check(o)
        body = dict(o.ref or {})
        if o.opens:
            due = (self.feeds.now() + timedelta(days=self.bot.days)).date().isoformat()
            body |= {"due": due, "first_due": due, "extended": ""}
        self.note_reason(intent, body)
        super().submit(intent, o, protective=True)                  # the checks above already ran
        if not protective:
            self.db.execute("UPDATE intents SET protective=0 WHERE intent=?", (intent,))

    def entry(self, symbol: str) -> tuple[str, dict[str, Any]]:
        i = self.db.execute("SELECT intent FROM entries WHERE symbol=? AND kind='buy' ORDER BY n DESC LIMIT 1", (symbol,)).fetchone()[0]
        return i, self.reason(i)

    def stop_price(self, symbol: str) -> Decimal:
        lot, (_, r) = self.lot(symbol), self.entry(symbol)
        return lot.cost / lot.qty - D(str(r["stop"]))

    def holdings(self) -> list[Holding]:
        out = []
        for s in self.held():
            lot, (_, r), p = self.lot(s), self.entry(s), self.side_price(s, "SELL")
            p = p if p is not None else lot.cost / lot.qty
            est = p * lot.qty - self.fee(s, lot.qty, p) - lot.cost - self.open_fees(s)
            out.append(Holding(s, lot.horizon, lot.qty, lot.cost / lot.qty, est, r["due"], r["first_due"], bool(r["extended"]), r["extended"], s, self.advice(s)[0]))
        return out

    def open_fees(self, symbol: str) -> Decimal:
        i, _ = self.entry(symbol)
        return -sum((D(x[0]) for x in self.db.execute("SELECT amount FROM entries WHERE intent=? AND kind='fee'", (i,))), D(0))

    def _closed(self, symbol: str, horizon: str, protective: bool) -> None:
        super()._closed(symbol, horizon, protective)
        last = self.db.execute("SELECT intent FROM intents WHERE symbol=? AND side='SELL' AND state=? ORDER BY rowid DESC LIMIT 1", (symbol, FILLED)).fetchone()[0]
        i, r = self.entry(symbol)
        c: Closed = replace(self.out.closed[-1], reason=self.reason(last).get("why", ""), extended=r.get("extended", ""))
        self.out.closed[-1] = c
        self.put("sold " + symbol, self.feeds.now().isoformat(timespec="seconds"))
        self.db.execute("INSERT INTO finished(body) VALUES(?)", (json.dumps({**asdict(c), "at": self.feeds.now().isoformat(timespec="seconds"), "opened_because": r.get("why", ""), "ai": r.get("ai"), "risk": r.get("risk")}, default=str),))

    def finished(self) -> list[dict[str, Any]]:
        return [json.loads(r[0]) for r in self.db.execute("SELECT body FROM finished ORDER BY n DESC LIMIT 200")]

    # --- time ---
    def exit_reason(self, s: str) -> tuple[str, dict[str, Any] | None]:
        """Why an open trade should end now, or an empty text. The second value holds the trade's changed dates when it goes on past its planned date."""
        p, (i, r) = self.side_price(s, "SELL"), self.entry(s)
        b, x = self.ruled(s), self.study(s)
        if p is not None and p <= self.stop_price(s):
            return "Protective stop", None
        if b is not None and x and not r.get("own") and b.day[-1] >= self.bar_of(s, self.db.execute("SELECT at FROM reasons WHERE intent=?", (i,)).fetchone()[0]) and (w := rules.broken(self.bot.at(s), b, r.get("rule", ""))):
            return w, None                                      # only a bar that ended after the purchase can break the rule
        if self.today() < r["due"]:
            return "", None
        if self.bot.review and x is None and not r.get("own"):
            return "", None                                     # the date is a check of the rule, and the rule has no prices to look at yet
        if self.bot.review and x and not r.get("own"):
            due = (self.feeds.now() + timedelta(days=self.bot.days)).date().isoformat()
            return "", r | {"due": due, "first_due": due}
        if x and x[0].buy and not r["extended"] and not r.get("own"):
            return "", r | {"due": (datetime.fromisoformat(r["first_due"]) + timedelta(days=self.bot.extra_days)).date().isoformat(), "extended": f"Its rule still says buy: {x[0].why.lower()}"}
        return "Planned end date", None

    def resting(self, s: str) -> bool:
        """Is a sale that just failed too recent to try again?"""
        return False

    def _exits(self) -> None:
        for s in self.held():
            if self.busy(s) or self.feeds.why_not(s) or self.resting(s):
                continue
            why, longer = self.exit_reason(s)
            if longer:
                self.note_due(self.entry(s)[0], longer)
            if why:
                p, i = self.side_price(s, "SELL"), self.entry(s)[0]
                n = self.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0]
                self.submit(f"exit-{n}-{i}", Offer("SELL", s, self.lot(s).qty, "MARKET", p, D(0), D(0), False, self.bot.horizon, {"why": why}), protective=True)

    def note_due(self, intent: str, body: dict[str, Any]) -> None:
        self.db.execute("UPDATE reasons SET body=? WHERE intent=?", (json.dumps(body), intent))        # keeps the time of purchase

    def _limits(self) -> None:
        eq = self.equity()
        if eq is None:
            return
        lv, now = level(self.risk), self.feeds.now()
        if self.get("day") != self.today():
            self.put("day", self.today())
            self.put("day_value", str(eq))
        if D(self.get("peak") or "0") < eq:
            self.put("peak", str(eq))
        if eq <= D(self.get("day_value")) * (1 - lv.daily) and (self.get("halted_day") != self.today()):
            self.put("halted_day", self.today())
            self.put("halted_until", (now + timedelta(hours=24)).isoformat())
        if not self.get("fallen") and eq <= D(self.get("peak")) * (1 - lv.fall):
            self.put("fallen", now.isoformat())
        if (t := self.clock()) >= self._point:                       # one point an hour, refreshed each minute
            self._point = t + 60
            self.db.execute("INSERT OR REPLACE INTO value VALUES(?,?)", (f"{now:%Y-%m-%dT%H:00}", str(eq.quantize(CENT))))

    def go_on(self) -> None:
        """The owner has seen the fall limit and wants to continue. The fall is measured anew from here."""
        if self.get("fallen") and (eq := self.equity()) is not None:
            self.put("fallen", "")
            self.put("peak", str(eq))

    def tick(self) -> Events:
        t = self.clock()
        if t >= self._next:
            self._next = t + 0.5
            self.broker.work()
            self._book()
            self._exits()
            self._limits()
        out, self.out = self.out, Events()
        return out


def describe(d: PracticeDesk, symbol: str) -> dict[str, Any]:
    """Everything the app shows about one market."""
    k, q, x, b = kind(symbol), d.feeds.quotes.get(symbol), d.study(symbol), d.feeds.bars.get(symbol)
    age = (datetime.now(timezone.utc) - q.at).total_seconds() if q else None
    out: dict[str, Any] = {"symbol": symbol, "kind": k, "source": d.source(symbol), "days": SOURCES[k] if k == "crypto" else None, "assumed": d.assumed(symbol), "problem": d.feeds.why_not(symbol), "price": money(q.mid) if q else None,
                           "bid": money(d.side_price(symbol, "SELL")) if q else None, "ask": money(d.side_price(symbol, "BUY")) if q else None, "at": q.at.isoformat() if q else None, "age": age,
                           "chart": [], "rule": None, "ai": None}
    if b is not None:
        out["chart"] = [[a, float(c)] for a, c in zip(b.day[-120:], b.c[-120:])]
        if q and k != "fx":
            out["chart"].append([d.today(), float(q.mid)])
            out["change"] = float(q.mid) / float(b.c[-1]) - 1
        elif len(b.c) > 1:
            out["change"] = float(b.c[-1] / b.c[-2] - 1)
    word, why = d.advice(symbol)
    out["advice"] = {"word": word, "why": why}
    out["cost"] = d.cost(symbol)
    if x:
        out["rule"] = {"buy": x[0].buy, "why": x[0].why, "text": x[0].text}
        r = d.record(symbol)
        out["record"] = {**asdict(r), "text": r.text}
        out["ai"] = {**asdict(x[1]), "leads": x[1].leads, "veto": x[1].vetoes(x[2]), "cost": x[2]}
    return out

"""The decision and accounting engine shared by replay, offline, shadow and paper modes.

step() runs once per clock time in a fixed order: completed bars, resting fills, settlement and financing, risk,
monitoring, scheduled reviews (exits before entries), snapshot, then new bar opens and their fills.
The dashboard never imports this module.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Callable

import numpy as np

from .calendars import Session, get_calendar
from .config import INSTRUMENTS, Category, HorizonConfig, ProfileName, RunConfig
from .costs import (compute_fee, executable, exit_estimate, financing_amount_quote, round_price, sellable, settlement_days)
from .db import Store
from .extension import ExtensionInput, evaluate
from .forecasting import Forecast, ForecastProvider, persist_forecast, persist_score
from .horizons import PlanDates, PlanError, entry_session, extension_window, plan_dates
from .ledger import FillEffect, InsufficientCapital, Ledger, Sleeve
from .market import InstrumentData
from .models import Broker, BrokerEvent, Order, OrderState, Quote, Trade, VenueRules, trade_from_doc
from .orders import OrderManager
from .risk import RiskScope
from .simbroker import LATENCY, SimBroker
from .strategies import ROUTE, STRATEGY_VERSION, Ctx, Regime, Signal, entry_signal, regime, thesis_broken
from .util import D, D0, D1, dumps, ds, epoch, floor_step, from_epoch, iso, money, parse_iso, UTC

PORTFOLIO = "PORTFOLIO"
BLOCKING = ("UNKNOWN_ACTIVITY", "FILL_CORRECTION_REVIEW", "RECONCILIATION_MISMATCH")
CATS = (Category.SHORT, Category.MID, Category.LONG)


# ---------------------------------------------------------------------------------------------------------------------
class ReplayMarket:
    """Reveals bars in time order. Nothing beyond the current step is reachable through this object."""

    def __init__(self, data: dict[str, InstrumentData], rules: dict[str, VenueRules]):
        self.data, self.rules = data, rules
        self.bar: dict[str, int] = {}
        self._ref: dict[str, tuple[str, int]] = {}
        self._cache: dict[str, Quote] = {}
        self.mid_f: dict[str, float] = {}

    def start(self, ts: datetime) -> None:
        for s, d in self.data.items():
            i = int(np.searchsorted(d.cl, epoch(ts), side="right")) - 1
            if i >= 0:
                self.set_close(s, i)

    def set_close(self, s: str, i: int) -> None:
        self.bar[s], self._ref[s] = i, ("close", i)
        self.mid_f[s] = float(self.data[s].c[i])
        self._cache.pop(s, None)

    def set_open(self, s: str, i: int) -> None:
        self._ref[s] = ("open", i)
        self.mid_f[s] = float(self.data[s].o[i])
        self._cache.pop(s, None)

    def quote(self, s: str) -> Quote | None:
        if s not in self._cache:
            if s not in self._ref:
                return None
            k, i = self._ref[s]
            d = self.data[s]
            self._cache[s] = d.quote_at_close(i, self.rules[s]) if k == "close" else d.quote_at_open(i, self.rules[s])
        return self._cache[s]


class RuleSignals:
    """Router or fixed strategies. Router state (current strategy, last switch) is kept by the engine's key value store."""

    def __init__(self, cfg: RunConfig, data: dict[str, InstrumentData]):
        self.cfg, self.data = cfg, data

    def ctx(self, sym: str, cat: Category, session: int, bar: int) -> Ctx:
        return Ctx(self.data[sym], cat, self.cfg.strategy[cat], bar, session, INSTRUMENTS[sym].allow_short)

    def scan(self, sym: str, cat: Category, session: int, bar: int, kv: Callable[[str], dict | None],
             put: Callable[[str, dict], None]) -> tuple[Regime, dict[str, Any], Signal, str | None]:
        c = self.ctx(sym, cat, session, bar)
        reg, inputs = regime(c)
        stop = float(self.cfg.horizons[cat].stop_atr_mult)
        if not self.cfg.router:
            best = Signal("none", 0, "STRATEGY_NOT_CONFIGURED")
            for k, name in self.cfg.strategies:
                if k == cat:
                    best = entry_signal(name, c, stop)
                    if best.direction:
                        break
            return reg, inputs, best, None
        if cat == Category.LONG:
            return reg, inputs, entry_signal(self.cfg.long_preset, c, stop), None
        key = f"router:{sym}:{cat.value}"
        st = kv(key) or {"strategy": None, "scan": 0, "switched": -10**6}
        st["scan"] += 1
        want, note = ROUTE.get(reg), None
        if want and want != st["strategy"]:
            if st["scan"] - st["switched"] < self.cfg.switch_cooldown_scans and st["strategy"]:
                put(key, st)
                return reg, inputs, Signal(st["strategy"], 0, "SWITCH_COOLDOWN",
                                           inputs={"wanted": want, "scans_since_switch": st["scan"] - st["switched"]}), None
            note = f"{st['strategy'] or 'none'} to {want} because the regime is {reg.value}"
            st |= {"strategy": want, "switched": st["scan"]}
        put(key, st)
        if reg == Regime.INSUFFICIENT_DATA:
            return reg, inputs, Signal("router", 0, "INSUFFICIENT_DATA"), note
        if want is None:
            return reg, inputs, Signal("router", 0, "REGIME_ABSTAIN"), note
        return reg, inputs, entry_signal(want, c, stop), note

    def thesis(self, t: Trade, session: int, bar: int) -> tuple[bool, str, dict[str, Any]]:
        return thesis_broken(t.strategy, self.ctx(t.symbol, Category(t.category), session, bar), t.direction)


@dataclass
class Scan:
    sleeve_id: str
    symbols: list[str]
    cats: list[Category]
    at: datetime
    session: Session
    expires: datetime
    cal: str


@dataclass
class Candidate:
    symbol: str
    category: Category
    signal: Signal
    regime: Regime
    forecast: Forecast | None
    baseline: Forecast | None
    qty: Decimal
    bound: Decimal
    cash: Decimal
    exposure: Decimal
    score: Decimal
    detail: dict[str, Any]
    quote: Quote
    stop_price: Decimal | None
    plan: PlanDates | None


REASON = {
    "INSUFFICIENT_DATA": "Not enough completed history for this rule.",
    "REGIME_ABSTAIN": "The market fits none of the tested regimes, so the bot deliberately waits.",
    "SWITCH_COOLDOWN": "The regime changed, but the strategy switch cooldown is still running.",
    "NO_TREND": "Trend strength is too low.", "PRICE_AGAINST_TREND": "Price is on the wrong side of the trend average.",
    "TREND_DOWN_LONG_ONLY": "The trend is down and this market is long only.", "NOT_STRETCHED": "Price is not stretched far enough from its average.",
    "NO_BREAKOUT": "Price did not break out of its prior range.", "STRATEGY_NOT_CONFIGURED": "This run has no strategy for this category.",
    "STALE_QUOTE": "The latest quote is too old to trade on.", "STALE_FX_RATE": "The currency conversion rate is too old.",
    "SPREAD_TOO_WIDE": "The spread is wider than the limit.", "NO_FORECAST": "No usable forecast exists, so the expected edge cannot be checked.",
    "EDGE_BELOW_COST": "The expected gain does not cover estimated costs plus the uncertainty allowance.",
    "BELOW_VENUE_MINIMUM": "The affordable size is below the venue's minimum order.",
    "CAPITAL_OCCUPIED": "The allocation's money is already in use.", "EXIT_NOT_FEASIBLE": "At the stop price the position would be too small for the venue to accept a sale.",
    "ALREADY_HOLDING": "A trade of this category is already open in this market.", "CONFLICTING_DIRECTION": "Another plan holds the opposite direction in this market.",
    "DAILY_LOSS_HALT": "New entries are paused after a 5% daily loss.", "DRAWDOWN_HALT": "New entries are stopped after a 15% drawdown until a manual reset.",
    "RECONCILIATION_REVIEW": "Unexplained account activity is under review.", "PLAN_REJECTED": "The holding plan does not fit its category.",
    "MISSED_WINDOW": "The entry window closed before the decision could be made.",
}


class Engine:
    def __init__(self, store: Store, cfg: RunConfig, run_id: str, market: Any, broker: Broker, provider: ForecastProvider,
                 clock: Any, *, signals: Any = None, extra_rates: dict[str, tuple[Decimal, str]] | None = None,
                 start: datetime | None = None, end: datetime | None = None):
        self.store, self.cfg, self.run_id, self.market, self.broker, self.provider, self.clock = (
            store, cfg, run_id, market, broker, provider, clock)
        self.data: dict[str, InstrumentData] = market.data
        self.sim = isinstance(broker, SimBroker)
        self.extra_rates = extra_rates or {}
        self.signals = signals or RuleSignals(cfg, self.data)
        self.ledger = Ledger(store, run_id, self.rate)
        self.trades: dict[str, Trade] = {}
        self._residual: set[str] = set()
        for r in store.all("SELECT doc, status FROM trades WHERE run_id=?", (run_id,)):
            t = trade_from_doc(json.loads(r["doc"]))
            self.trades[t.trade_id] = t
            if t.status == "CLOSED" and (lot := self.ledger.lots.get(t.trade_id)) and lot.qty != 0:
                self._residual.add(t.trade_id)
        self.open: dict[str, Trade] = {k: t for k, t in self.trades.items() if t.status in ("OPEN", "PLANNED")}
        self.om = OrderManager(self.ledger, broker, self.trades, clock.now, self)
        self._dn = store.one("SELECT COUNT(*) FROM decisions WHERE run_id=?", (run_id,))[0]
        self._kv: dict[str, dict] = {r["scope"]: json.loads(r["doc"]) for r in
                                     store.all("SELECT scope, doc FROM risk_state WHERE run_id=?", (run_id,))}
        self.scopes: dict[str, RiskScope] = {k[5:]: RiskScope.load(v) for k, v in self._kv.items() if k.startswith("risk:")}
        self.shadows: dict[str, dict] = {k[7:]: v for k, v in self._kv.items() if k.startswith("shadow:") and not v.get("done")}
        self._exiting: set[str] = {k for k, t in self.open.items() if t.exit_requested_at and t.status == "OPEN"}
        self._open_incidents: set[str] = set()
        for r in store.all("SELECT incident_id, status FROM incidents WHERE run_id=? ORDER BY seq", (run_id,)):
            (self._open_incidents.add if r["status"] == "OPEN" else self._open_incidents.discard)(r["incident_id"])
        self.scans: list[Scan] = []
        self._touched: set[str] = set()
        self._fast: dict[str, tuple] = {}
        self._schedule: list[tuple[int, str, str, Session]] = []
        self._sp = 0
        self._passive_done = False
        self._sleeve_of = {s: sl for sl, x in self.ledger.sleeves.items() for s in x.symbols}
        if start and end:
            self.build_schedule(start, end)

    # --- small helpers -------------------------------------------------------
    def now(self) -> datetime:
        return self.clock.now()

    @property
    def blocked(self) -> bool:
        """Entries stop while account activity is unexplained. Exits continue."""
        return any(i.startswith(BLOCKING) for i in self._open_incidents)

    def clear_review(self, kind: str, operator: str, why: str) -> int:
        """Audited manual release after a person has looked at the account."""
        if kind not in BLOCKING or not operator or not why:
            raise ValueError(f"needs one of {BLOCKING}, an operator and a reason")
        ids = sorted(i for i in self._open_incidents if i.startswith(kind + ":"))
        with self.store.tx():
            self.ledger.event("REVIEW_CLEARED", self.now(), {"kind": kind, "incidents": ids, "operator": operator, "why": why})
            for i in ids:
                self.incident(kind, f"Reviewed by {operator}: {why}", "", "", key=i.split(":", 1)[1], status="RESOLVED")
        return len(ids)

    def kv(self, key: str) -> dict | None:
        return self._kv.get(key)

    def put(self, key: str, doc: dict) -> None:
        self._kv[key] = doc
        self.store.conn.execute("INSERT OR REPLACE INTO risk_state VALUES(?,?,?)", (self.run_id, key, dumps(doc)))

    def cal(self, sym: str):
        return get_calendar(INSTRUMENTS[sym].calendar)

    def rate(self, asset: str) -> tuple[Decimal, str]:
        """USD value of one unit of an asset, with its source."""
        if asset == "USD":
            return D1, "identity"
        if asset == "USDT":
            return self.cfg.costs.usd_usdt_rate, self.cfg.costs.usd_usdt_source
        if asset in self.extra_rates:
            return self.extra_rates[asset]
        for sym, ins in INSTRUMENTS.items():
            if sym in self.data and ins.market == "fx" and (q := self.market.quote(sym)):
                if ins.quote == asset and ins.base == "USD":
                    return D1 / q.mid, f"{sym} mid {ds(q.mid)} at {iso(q.ts)}"
                if ins.base == asset and ins.quote == "USD":
                    return q.mid, f"{sym} mid {ds(q.mid)} at {iso(q.ts)}"
        raise KeyError(f"no conversion rate for {asset}")

    def asset_usd(self) -> dict[str, Decimal]:
        out = {"USD": D1, "USDT": self.cfg.costs.usd_usdt_rate, **{k: v[0] for k, v in self.extra_rates.items()}}
        return out

    def exposure_of(self, sym: str, qty: Decimal) -> Decimal:
        """Gross base currency notional in USD, independent of margin."""
        ins, q = INSTRUMENTS[sym], self.market.quote(sym)
        if ins.market == "fx" and ins.base == "USD":
            return abs(qty)
        return abs(qty) * q.mid * self.rate(ins.quote)[0]

    def settles_at(self, symbol: str, side: str, ts: datetime) -> datetime | None:
        r = self.broker.rules(symbol)
        n = settlement_days(r, ts)
        if n == 0 or side != "SELL":
            return None
        c = self.cal(symbol)
        return c.offset(c.last_session_opened(ts), n).open

    def incident(self, kind: str, message: str, action: str, resume: str, *, symbol: str | None = None,
                 trade_id: str | None = None, key: str | None = None, status: str = "OPEN") -> None:
        iid = f"{kind}:{key or trade_id or symbol or ''}"
        if (status == "OPEN") == (iid in self._open_incidents):
            return
        (self._open_incidents.add if status == "OPEN" else self._open_incidents.discard)(iid)
        self.store.insert("incidents", dict(run_id=self.run_id, incident_id=iid, status=status, kind=kind, symbol=symbol,
                                            trade_id=trade_id, message=message, action=action, resume=resume, known_at=iso(self.now())))

    def decide(self, action: str, code: str, reason: str, *, sym: str | None = None, cat: str | None = None, strategy: str | None = None,
               reg: str | None = None, trade: str | None = None, forecast: str | None = None, sleeve: str | None = None,
               scheduled: datetime | None = None, detail: dict | None = None, did: str | None = None) -> str:
        did = did or self.next_decision_id()
        self.store.insert("decisions", dict(
            decision_id=did, run_id=self.run_id, sleeve_id=sleeve or (self._sleeve_of.get(sym) if sym else None), symbol=sym, category=cat,
            strategy=strategy, strategy_version=STRATEGY_VERSION, regime=reg, action=action, reason_code=code, reason=reason,
            trade_id=trade, forecast_id=forecast, scheduled_for=iso(scheduled) if scheduled else None, detail=detail or {},
            feed_key=f"{sym}|{cat}|{action}|{code}|{trade or ''}", known_at=iso(self.now())))
        return did

    def next_decision_id(self) -> str:
        self._dn += 1
        return f"{self.run_id}:D{self._dn:06d}"

    # --- schedule ------------------------------------------------------------
    def build_schedule(self, start: datetime, end: datetime) -> None:
        cals = {INSTRUMENTS[s].calendar for s in self.cfg.symbols if s in self.data}
        ev = []
        for name in sorted(cals):
            c = get_calendar(name)
            done = self.kv(f"review:{name}")                 # after a restart, continue behind the last finished review
            first = min(start, parse_iso(done["at"]) + timedelta(seconds=1)) if done else start
            for s in c.between(first, end):
                if done and iso(c.review_time(s)) <= done["at"]:
                    continue
                ev.append((epoch(c.review_time(s)), "review", name, s))
                sh = self.cfg.horizons[Category.SHORT]
                if sh.intraday:
                    x = s.open + sh.scan_offset_bars * timedelta(minutes=30)
                    if start <= x < c.review_time(s):
                        ev.append((epoch(x), "intraday", name, s))
        self._schedule = sorted(ev, key=lambda e: (e[0], e[2], e[1]))
        self._sp = 0

    # --- main step -----------------------------------------------------------
    def step(self, t: datetime, closes: list[tuple[str, int]], opens: list[tuple[str, int]]) -> None:
        self.clock.set(t)
        te = epoch(t)
        for s, i in closes:
            self.market.set_close(s, i)
            if self.sim:
                self.broker.on_range(s, i)
        self.om.drain()
        if self.om.orders and self.om.uncertain():
            self.om.reconcile()
        if self.shadows and closes:
            self._shadow_range(closes, t)
        self.ledger.settle(t)
        if self.open:
            self._financing(t)
        self._risk(t)
        if self.open and not self.broker.resting_stops:
            self._watch_levels()
        if self.open and closes:
            self._monitor(t, {s for s, _ in closes})
        while self._sp < len(self._schedule) and self._schedule[self._sp][0] <= te:
            at, kind, cal, sess = self._schedule[self._sp]
            self._sp += 1
            (self._review if kind == "review" else self._intraday)(from_epoch(at), cal, sess)
        if self._exiting:
            self._advance_exits()
        if self.scans:
            self._process_scans()
        if te % 86400 == 0:
            self.snapshot(t)
        if opens:
            if self.sim:
                self.clock.set(t + LATENCY)
            self._corporate_actions(t, opens)
            for s, i in opens:
                self.market.set_open(s, i)
                if self.sim:
                    self.broker.on_open(s, i)
            self.om.drain()
            if self.shadows:
                self._shadow_open(opens, t)
        if self.om.orders or self._exiting or self.scans:
            self._expire()
            if self._exiting:
                self._advance_exits()
            if self.scans:
                self._process_scans()
            self._overdue()

    def run(self, start: datetime, end: datetime) -> None:
        """Replay every bar in (start, end]."""
        times: list[np.ndarray] = []
        a, b = epoch(start), epoch(end)
        for d in self.data.values():
            for arr in (d.op, d.cl):
                times.append(arr[(arr > a) & (arr <= b)])
        if not self._schedule:
            self.build_schedule(start, end)
        times.append(np.array([e[0] for e in self._schedule], dtype=np.int64))
        times.append(np.arange((a // 86400 + 1) * 86400, b + 1, 86400, dtype=np.int64))
        syms = list(self.data.items())
        for te in np.unique(np.concatenate(times)).tolist():
            closes = [(s, d.pos_close[te]) for s, d in syms if te in d.pos_close]
            opens = [(s, d.pos_open[te]) for s, d in syms if te in d.pos_open]
            with self.store.tx():
                self.step(from_epoch(te), closes, opens)

    # --- time based postings -------------------------------------------------
    def _financing(self, t: datetime) -> None:
        for tid, tr in list(self.open.items()):
            lot = self.ledger.lots.get(tid)
            if lot is None or lot.qty == 0:
                continue
            r = self.broker.rules(tr.symbol)
            if r.accounting != "margin" or not self.sim:
                continue
            c = self.cal(tr.symbol)
            s = c.last_session_opened(t - timedelta(seconds=1))
            if s.close != t:
                continue
            days = 3 if s.label.weekday() == 2 else 1
            mid = self.market.quote(tr.symbol).mid
            qr, src = self.rate(INSTRUMENTS[tr.symbol].quote)
            amt = (financing_amount_quote(r, lot.qty, mid, days) * qr).quantize(r.accounting_quantum)
            if amt:
                self.ledger.financing(tr, amt, t, {"days": days, "rate": r.financing_long if lot.qty > 0 else r.financing_short,
                                                   "conversion": src, "assumption": r.source})

    def post_broker_cash(self, kind: str, symbol: str, amount_usd: Decimal, ts: datetime, ref: str, detail: dict[str, Any]) -> bool:
        """Financing or a dividend reported by a real venue, shared over the open lots of that market by size. Booked once per venue reference."""
        if self.kv(f"cashref:{ref}"):
            return False
        lots = [(tid, abs(l.qty)) for tid, l in sorted(self.ledger.lots.items()) if l.symbol == symbol and l.qty != 0 and self.trades[tid].status == "OPEN"]
        total = sum((q for _, q in lots), D0)
        with self.store.tx():
            self.put(f"cashref:{ref}", {"at": iso(ts), "amount": ds(amount_usd), "kind": kind})
            if not total:
                self.incident("UNATTRIBUTED_CASH", f"The venue reported {kind} of ${amount_usd} for {symbol}, but this run holds nothing there.", "It is recorded and not credited.",
                              "Manual review.", symbol=symbol, key=ref)
                return False
            left = amount_usd
            for k, (tid, q) in enumerate(lots):
                part = left if k == len(lots) - 1 else (amount_usd * q / total).quantize(Decimal("0.0001"))
                left -= part
                (self.ledger.financing if kind == "financing" else self.ledger.dividend)(self.trades[tid], part, ts, {**detail, "venue_reference": ref})
                self.ledger.save_trade(self.trades[tid], ts)
        return True

    def _corporate_actions(self, t: datetime, opens: list[tuple[str, int]]) -> None:
        for sym, _ in opens:
            acts = self.data[sym].actions
            if not acts:
                continue
            c = self.cal(sym)
            s = c.session_at(t)
            if s is None or s.open != t:
                continue
            for a in acts:
                if a.ex_date != s.label.isoformat():
                    continue
                for tid in [k for k, l in self.ledger.lots.items() if l.symbol == sym and l.qty != 0]:
                    tr, lot = self.trades[tid], self.ledger.lots[tid]
                    if a.kind == "dividend":
                        pay = c.on_or_after(datetime.fromisoformat(a.pay_date).date()).open if a.pay_date else t
                        amt = (lot.qty * a.amount).quantize(Decimal("0.01"))
                        with self.store.tx():
                            eid = self.ledger.event("DIVIDEND", t, {"per_share": a.amount, "qty": lot.qty, "amount": amt, "pay_date": a.pay_date,
                                                                    "source": a.source}, sleeve=lot.sleeve_id, trade=tid)
                            if amt:
                                self.ledger.cash(eid, lot.sleeve_id, "USD", amt, "dividend", t, trade=tid, category=lot.category,
                                                 bucket="unsettled", settles_at=pay)
                                tr.dividends_usd += amt
                    elif a.kind == "split":
                        self.ledger.split(tr, a.amount, t, {"source": a.source})
                        for f in ("stop_price", "stop_distance", "take_profit"):
                            if getattr(tr, f) is not None:
                                setattr(tr, f, getattr(tr, f) / a.amount)
                        tr.split_ratio *= a.amount
                        for o in self.om.for_trade(tid, "protect"):
                            self.om.request_cancel(o, "split adjustment")
                    elif a.kind == "delist":
                        self._delist(tr, lot, a.amount, t)
                    self._touched.add(tid)
                    self.ledger.save_trade(tr, t, "CORPORATE_ACTION", {"kind": a.kind, "amount": a.amount})
                if a.kind == "split" and self.sim:
                    self.broker.adjust_position(sym, a.amount)
                self.om.drain()
                for tr in list(self.open.values()):
                    if tr.symbol == sym:
                        self._sync_protection(tr)

    def _delist(self, tr: Trade, lot: Any, cash_per_share: Decimal, t: datetime) -> None:
        for o in self.om.for_trade(tr.trade_id):
            self.om.request_cancel(o, "instrument delisted")
        self.om.drain()
        self._mark_exit(tr, "DELISTED", "The instrument was delisted and paid out in cash.", {"cash_per_share": cash_per_share}, decide=True)
        o = self._order(tr, "exit", "MARKET", None, [(tr.trade_id, abs(lot.qty))])
        o.state = OrderState.ACKNOWLEDGED
        self.om.handle(BrokerEvent("FILL", o.client_order_id, self.now(), None, f"delist:{tr.trade_id}", abs(lot.qty), cash_per_share,
                                   D0, "USD", cash_per_share, D0, D0, "cash payment on delisting"))
        if self.sim:
            self.broker._pos.pop(tr.symbol, None)

    # --- valuation -----------------------------------------------------------
    def _fast_equity(self, sl: str) -> float:
        """Float valuation used only to decide whether an exact valuation is needed."""
        v = self._fast.get(sl)
        if v is None or v[0] != self.ledger.version:
            cash = sum(float((b[0] + b[1]) * self.rate(a)[0]) for (s, a), b in self.ledger.bal.items() if s == sl and (b[0] or b[1]))
            lots = [(l.symbol, float(l.qty), float(l.cost_quote), INSTRUMENTS[l.symbol]) for l in self.ledger.lots.values()
                    if l.sleeve_id == sl and l.qty != 0]
            v = (self.ledger.version, cash, lots)
            self._fast[sl] = v
        eq, mf = v[1], self.market.mid_f
        for sym, q, cost, ins in v[2]:
            m = mf[sym]
            if ins.market == "fx":
                eq += (q * m - cost) * (1.0 if ins.quote == "USD" else 1.0 / m if ins.base == "USD" else 1.0)
            else:
                eq += q * m
        return eq

    def lot_value(self, tid: str) -> dict[str, Decimal]:
        """Marked value and liquidation value of one lot in USD."""
        lot = self.ledger.lots.get(tid)
        if lot is None or lot.qty == 0:
            return {"marked": D0, "nlv": D0, "residual": D0, "exposure": D0, "qty": D0}
        r, q, ins = self.broker.rules(lot.symbol), self.market.quote(lot.symbol), INSTRUMENTS[lot.symbol]
        qr = self.rate(ins.quote)[0]
        est = exit_estimate(r, q, lot.qty, 1 if lot.qty > 0 else -1, self.now())
        if r.accounting == "spot":
            marked = lot.qty * q.mid * qr
            nlv = est.net_quote * qr
        else:
            marked = (lot.qty * q.mid - lot.cost_quote) * qr
            nlv = ((lot.qty * est.price - lot.cost_quote) - est.fee_quote) * qr
        return {"marked": money(marked), "nlv": money(nlv), "residual": money(est.residual * q.mid * qr), "exposure": money(self.exposure_of(lot.symbol, lot.qty)),
                "qty": lot.qty, "exec": est.price, "exit_fee": money(est.fee_quote * qr), "mid": q.mid}

    def value(self, sl: str) -> dict[str, Decimal]:
        settled = sum((b[0] * self.rate(a)[0] for (s, a), b in self.ledger.bal.items() if s == sl and b[0]), D0)
        unsettled = sum((b[1] * self.rate(a)[0] for (s, a), b in self.ledger.bal.items() if s == sl and b[1]), D0)
        v = dict(settled=money(settled), unsettled=money(unsettled), inventory=D0, residual=D0, exposure=D0, nlv_inv=D0)
        for tid, lot in self.ledger.lots.items():
            if lot.sleeve_id == sl and lot.qty != 0:
                x = self.lot_value(tid)
                v["inventory"] += x["marked"]
                v["nlv_inv"] += x["nlv"]
                v["residual"] += x["residual"]
                v["exposure"] += x["exposure"]
        v["cash"] = v["settled"] + v["unsettled"]
        v["equity"] = v["cash"] + v["inventory"]
        v["nlv"] = v["cash"] + v["nlv_inv"]
        return v

    def trade_net(self, tid: str) -> tuple[Decimal, Decimal]:
        """(net result marked at mid, net result after estimated exit costs), lifetime of the trade in USD."""
        c, x = self.ledger.trade_cash[tid], self.lot_value(tid)
        lot = self.ledger.lots.get(tid)
        if lot is not None and lot.qty != 0 and self.trades[tid].status == "CLOSED":
            return money(c + x["marked"]), money(c + x["marked"])      # residual kept at its mark, shown separately
        extra = x["residual"] if lot is not None and self.broker.rules(lot.symbol).accounting == "spot" else D0
        return money(c + x["marked"]), money(c + x["nlv"] + extra)

    # --- risk ----------------------------------------------------------------
    def _scope(self, name: str, equity: Callable[[], Decimal]) -> RiskScope:
        if name not in self.scopes:
            e = equity()
            self.scopes[name] = RiskScope(name, self.now().date().isoformat(), e, e)
            self.put(f"risk:{name}", self.scopes[name].doc())
        return self.scopes[name]

    def _risk(self, t: datetime) -> None:
        if self.cfg.benchmark != "none":
            return
        day = t.date().isoformat()
        total_f, held = 0.0, False
        for sl in self.ledger.sleeves:
            sc = self._scope(sl, lambda s=sl: self.value(s)["equity"])
            f = self._fast_equity(sl)
            total_f += f
            holds = bool(self._fast[sl][2])
            held |= holds
            if holds or sc.day != day or (sc.halt_until and t >= sc.halt_until):
                self._risk_scope(sc, f, day, t, lambda s=sl: self.value(s)["equity"])
        sc = self._scope(PORTFOLIO, self._portfolio_equity)
        if held or sc.day != day or (sc.halt_until and t >= sc.halt_until):
            self._risk_scope(sc, total_f, day, t, self._portfolio_equity)

    def _portfolio_equity(self) -> Decimal:
        return sum((self.value(s)["equity"] for s in self.ledger.sleeves), D0)

    def _risk_scope(self, sc: RiskScope, f: float, day: str, t: datetime, exact: Callable[[], Decimal]) -> None:
        cfg, eps = self.cfg.risk, 1e-7 * max(1.0, f)
        near = (f <= float(sc.day_start) * (1 - float(cfg.daily_loss_pct)) + eps or f <= float(sc.hwm) * (1 - float(cfg.drawdown_pct)) + eps
                or f > float(sc.hwm) + eps)
        if sc.day == day and not near and not (sc.halt_until and t >= sc.halt_until):
            return
        eq = exact()
        sc.roll_day(t, eq)
        ev = sc.update(t, eq, cfg)
        self.put(f"risk:{sc.scope}", sc.doc())
        for e in ev:
            if e == "NEW_HIGH":
                continue
            self.ledger.event(e, t, {"scope": sc.scope, "equity": eq, "day_start": sc.day_start, "high_water": sc.hwm,
                                     "until": sc.halt_until}, sleeve=None if sc.scope == PORTFOLIO else sc.scope)
            who = "the whole portfolio" if sc.scope == PORTFOLIO else self.ledger.sleeves[sc.scope].name
            if e == "DAILY_LOSS_HALT":
                self.incident(e, f"Equity of {who} fell 5% or more since the start of the UTC day.", "New entries are paused; exits continue.",
                              f"Expires automatically at {iso(sc.halt_until)}.", key=sc.scope)
            elif e == "DRAWDOWN_HALT":
                self.incident(e, f"Equity of {who} is 15% or more below its high of ${sc.hwm:.4f}.", "New entries are stopped; exits continue.",
                              "An audited manual reset: python -m horizonlab reset-drawdown.", key=sc.scope)
            elif e == "DAILY_HALT_EXPIRED":
                self.incident("DAILY_LOSS_HALT", "The 24 hour halt expired.", "", "", key=sc.scope, status="RESOLVED")
            if e.endswith("_HALT"):
                for o in list(self.om.orders.values()):
                    if o.purpose == "entry" and (sc.scope == PORTFOLIO or o.sleeve_id == sc.scope):
                        self.om.request_cancel(o, e)
                self.om.drain()

    def halted(self, sl: str) -> str | None:
        for s in (sl, PORTFOLIO):
            if s in self.scopes and (h := self.scopes[s].halted(self.now())):
                return h
        return None

    def reset_drawdown(self, scope: str, operator: str, why: str) -> None:
        """Audited manual reset. The high water mark restarts at current equity."""
        if not operator or not why:
            raise ValueError("operator and reason are required")
        sc = self.scopes[scope]
        eq = self._portfolio_equity() if scope == PORTFOLIO else self.value(scope)["equity"]
        with self.store.tx():
            self.ledger.event("DRAWDOWN_RESET", self.now(), {"scope": scope, "operator": operator, "why": why, "old_high": sc.hwm, "new_high": eq})
            sc.dd_since, sc.hwm = None, eq
            self.put(f"risk:{scope}", sc.doc())
            self.incident("DRAWDOWN_HALT", f"Reset by {operator}: {why}", "", "", key=scope, status="RESOLVED")

    # --- monitoring ----------------------------------------------------------
    def fresh(self, sym: str) -> bool:
        q = self.market.quote(sym)
        return q is not None and q.age(self.now()) <= self.cfg.risk.max_quote_age_s

    def _watch_levels(self) -> None:
        """Stops and targets for venues where this engine, not the exchange, watches them. Needs a fresh quote and an open market."""
        for tr in list(self.open.values()):
            if tr.status != "OPEN" or tr.exit_requested_at or tr.open_ended or not self.fresh(tr.symbol) or not self.cal(tr.symbol).is_open(self.now()):
                continue
            q, up = self.market.quote(tr.symbol), tr.direction > 0
            out = q.bid if up else q.ask
            if tr.stop_price is not None and ((q.mid <= tr.stop_price) if up else (q.mid >= tr.stop_price)):
                self.request_exit(tr, "PROTECTIVE_STOP", "Price reached the protective stop.", {"mid": q.mid, "stop": tr.stop_price, "watched_by": "engine"})
            elif tr.take_profit is not None and ((out >= tr.take_profit) if up else (out <= tr.take_profit)):
                self.request_exit(tr, "TARGET_REACHED", "The profit target was reached.", {"executable": out, "target": tr.take_profit, "watched_by": "engine"})

    def recover(self) -> None:
        """Run once after a restart, before anything new is decided. Venue facts come first, then protection."""
        self.om.recover()
        self.om.drain()
        with self.store.tx():
            for tr in list(self.open.values()):
                if tr.status == "OPEN" and tr.exit_requested_at:
                    self._exiting.add(tr.trade_id)
                elif tr.status == "OPEN":
                    self._sync_protection(tr)
        if self._exiting:
            self._advance_exits()

    def _monitor(self, t: datetime, closed: set[str]) -> None:
        for tr in list(self.open.values()):
            if tr.symbol not in closed or tr.status != "OPEN" or tr.exit_requested_at or tr.open_ended:
                continue
            if tr.category == Category.SHORT.value and tr.active_deadline and t < tr.active_deadline:
                bad, why, inp = self.signals.thesis(tr, self.cal(tr.symbol).last_session_opened(t - timedelta(seconds=1)).index, self.market.bar[tr.symbol])
                if bad:
                    self.request_exit(tr, "THESIS_BROKEN", why, inp)

    # --- scheduled reviews ---------------------------------------------------
    def _review(self, at: datetime, calname: str, s: Session) -> None:
        syms = [x for x in self.cfg.symbols if x in self.data and INSTRUMENTS[x].calendar == calname]
        for tr in sorted((x for x in self.open.values() if x.symbol in syms and x.status == "OPEN"), key=lambda x: x.trade_id):
            self._manage(tr, at, s)
        self.put(f"review:{calname}", {"at": iso(at)})
        if self.cfg.benchmark == "passive":
            self._buy_passive(syms, at)
            return
        if self.cfg.benchmark == "cash":
            return
        cal = get_calendar(calname)
        first_m, first_y = cal.is_first_of_month(s), cal.is_first_of_year(s)
        cats = []
        for c in self.cfg.categories:
            h = self.cfg.horizons[c]
            if h.intraday:
                continue
            sched = "year" if c == Category.LONG and self.cfg.long_preset == "annual_rebalance" else h.schedule
            if sched == "session" or (sched == "month" and first_m) or (sched == "year" and first_y):
                cats.append(c)
        self._queue_scan(at, calname, s, syms, cats)

    def _intraday(self, at: datetime, calname: str, s: Session) -> None:
        if self.cfg.benchmark == "none" and Category.SHORT in self.cfg.categories:
            self._queue_scan(at, calname, s, [x for x in self.cfg.symbols if x in self.data and INSTRUMENTS[x].calendar == calname], [Category.SHORT])

    def _queue_scan(self, at: datetime, calname: str, s: Session, syms: list[str], cats: list[Category]) -> None:
        if not cats:
            return
        by: dict[str, list[str]] = defaultdict(list)
        for x in syms:
            by[self._sleeve_of[x]].append(x)
        for sl, xs in by.items():
            done = self.kv(f"scan:{sl}")
            if done and done["at"] >= iso(at):
                continue                             # finished before a restart
            win = max(self.cfg.horizons[c].entry_window_bars for c in cats)
            self.scans.append(Scan(sl, sorted(xs), cats, at, s, at + win * timedelta(minutes=30), calname))

    def _process_scans(self) -> None:
        keep, now = [], self.now()
        for sc in self.scans:
            busy = any(t.sleeve_id == sc.sleeve_id and t.exit_requested_at and t.symbol in sc.symbols for t in self.open.values() if t.status == "OPEN")
            if busy and now < sc.expires:
                keep.append(sc)                      # exits go first; entries wait inside their published window
                continue
            if now > sc.expires:
                for x in sc.symbols:
                    for c in sc.cats:
                        self.decide("SKIP", "MISSED_WINDOW", REASON["MISSED_WINDOW"], sym=x, cat=c.value, scheduled=sc.at)
            else:
                self._entries(sc)
            self.put(f"scan:{sc.sleeve_id}", {"at": iso(sc.at)})
        self.scans = keep

    def _entries(self, sc: Scan) -> None:
        cats = [c for c in CATS if c in sc.cats]
        rot = self.kv(f"rotation:{sc.sleeve_id}") or {"n": 0}
        k = rot["n"] % len(cats)
        order = cats[k:] + cats[:k]
        if len(cats) > 1:
            self.put(f"rotation:{sc.sleeve_id}", {"n": rot["n"] + 1})
        for rank, cat in enumerate(order):
            cands = [c for x in sc.symbols if (c := self._evaluate(x, cat, sc)) is not None]
            cands.sort(key=lambda c: (-c.score, c.symbol))
            for c in cands:
                c.detail["priority"] = {"category_order": [x.value for x in order], "category_rank": rank + 1, "score_net_benefit_per_risk": c.score,
                                        "tie_break": "symbol, ascending"}
                self._admit(c, sc)

    def _skip(self, sym: str, cat: Category, code: str, sig: Signal | None, reg: Regime | None, sc: Scan, detail: dict, fc: Forecast | None = None,
              text: str | None = None) -> None:
        self.decide("SKIP", code, text or REASON.get(code, code), sym=sym, cat=cat.value, strategy=sig.strategy if sig else None,
                    reg=reg.value if reg else None, forecast=fc.forecast_id if fc else None, scheduled=sc.at, detail=detail)

    def _evaluate(self, sym: str, cat: Category, sc: Scan) -> Candidate | None:
        """Turn a signal into a sized, costed and risk checked candidate, or record why not."""
        h, r, ins, now = self.cfg.horizons[cat], self.broker.rules(sym), INSTRUMENTS[sym], self.now()
        q, sl = self.market.quote(sym), self.ledger.sleeves[sc.sleeve_id]
        bar = self.market.bar.get(sym, -1)
        if q is None or bar < 0:
            self._skip(sym, cat, "STALE_QUOTE", None, None, sc, {})
            return None
        reg, regin, sig, switch = self.signals.scan(sym, cat, sc.session.index, bar, self.kv, self.put)
        if switch:
            self.decide("SWITCH", "REGIME_CHANGE", f"Strategy switched from {switch}.", sym=sym, cat=cat.value, strategy=sig.strategy, reg=reg.value,
                        scheduled=sc.at, detail={"inputs": regin})
        checks: dict[str, Any] = {}
        detail: dict[str, Any] = {"regime_inputs": regin, "signal": {"direction": sig.direction, "code": sig.reason_code, "inputs": sig.inputs},
                                  "quote": {"bid": q.bid, "ask": q.ask, "mid": q.mid, "at": q.ts, "source": q.source, "simulated_spread": q.simulated_spread,
                                            "age_s": q.age(now)}, "checks": checks}
        skip = lambda code, fc=None, text=None: self._skip(sym, cat, code, sig, reg, sc, detail, fc, text)      # noqa: E731
        if sig.direction == 0:
            return skip(sig.reason_code)
        if any(t.symbol == sym and t.category == cat.value and t.status in ("OPEN", "PLANNED") for t in self.open.values()):
            return skip("ALREADY_HOLDING")
        if any(l.symbol == sym and l.qty * sig.direction < 0 for l in self.ledger.lots.values()) or \
                any(t.symbol == sym and t.direction * sig.direction < 0 for t in self.open.values()):      # planned entries count too
            return skip("CONFLICTING_DIRECTION")
        if (hc := self.halted(sc.sleeve_id)):
            return skip(hc)
        if self.blocked:
            return skip("RECONCILIATION_REVIEW")
        checks["quote_fresh"] = self.fresh(sym) and self.cal(sym).is_open(now)
        if not checks["quote_fresh"]:
            return skip("STALE_QUOTE")
        if ins.quote not in ("USD", "USDT") and ins.base != "USD":
            return skip("STALE_FX_RATE")
        checks["spread_ok"] = q.spread_bps <= self.cfg.risk.max_spread_bps
        if not checks["spread_ok"]:
            return skip("SPREAD_TOO_WIDE")
        try:
            plan = plan_dates(self.cal(sym), cat, h, sc.session)
        except PlanError as e:
            return skip("PLAN_REJECTED", None, str(e))
        fc, base = self.provider.at(sym, h.forecast_horizon, sc.at), self.provider.at(sym, h.forecast_horizon, sc.at, "zero")
        if self.cfg.entry_gate and (fc is None or fc.predicted is None):
            detail["forecast"] = {"abstained": fc.detail.get("abstain_reason") if fc else "none issued"}
            return skip("NO_FORECAST", fc)
        # --- size ---
        side, qr = "BUY" if sig.direction > 0 else "SELL", self.rate(ins.quote)[0]
        settled, res_cash, res_exp = self.ledger.available(sc.sleeve_id)
        inv = sum((self.exposure_of(l.symbol, l.qty) for l in self.ledger.lots.values() if l.sleeve_id == sc.sleeve_id and l.qty != 0), D0)
        fund_rate = self.rate(sl.funding_asset)[0]
        margin = self._margin_used(sc.sleeve_id)
        room = sl.cap_usd - inv - res_exp
        cash = (settled - res_cash) * fund_rate - margin
        bf = self.cfg.risk.slippage_bound_bps / 10000
        edge_px = q.ask if side == "BUY" else q.bid
        bound = round_price(edge_px * (1 + bf) if side == "BUY" else edge_px * (1 - bf), r.price_tick, side)
        unit_exp = (D1 if ins.base == "USD" and ins.market == "fx" else max(bound, edge_px) * qr)
        unit_cash = unit_exp * (r.margin_rate if r.accounting == "margin" else D1)
        eq = self.value(sc.sleeve_id)["equity"]
        stop_dist = D(round(sig.stop_distance, 10)) if sig.stop_distance else D0
        risk_usd = eq * h.risk_fraction
        fixed = sig.inputs.get("fixed_qty")
        want = D(fixed) if fixed is not None else floor_step(risk_usd / (stop_dist * qr), r.qty_step) if stop_dist > 0 else D0
        units = {"FX notional basis": "base units in USD"} if r.accounting == "margin" else {}

        def fees(n: Decimal) -> tuple[Decimal, Decimal]:
            a = compute_fee(r, side, n, edge_px, now, self.asset_usd(), self.cfg.costs.fee_mult if r.fee_schedule != "flat" else D1)
            b = compute_fee(r, "SELL" if side == "BUY" else "BUY", n, edge_px, now, self.asset_usd(), self.cfg.costs.fee_mult if r.fee_schedule != "flat" else D1)
            f = lambda x: x.amount * (edge_px * qr if x.asset == ins.base and ins.market != "fx" else self.rate(x.asset)[0])       # noqa: E731
            return f(a), f(b)

        qty = want
        for _ in range(6):
            fe, fx = fees(qty) if qty > 0 else (D0, D0)
            fr = (fe + fx) * self.cfg.risk.fee_reserve_mult
            over_e, over_c = qty * unit_exp + fr - room, qty * unit_cash + fr - cash
            if qty <= 0 or (over_e <= 0 and over_c <= 0):
                break
            qty = min(qty - r.qty_step, floor_step(min((room - fr) / unit_exp, (cash - fr) / unit_cash), r.qty_step))
        qty = max(qty, D0)
        fe, fx = fees(qty) if qty > 0 else (D0, D0)
        fr = (fe + fx) * self.cfg.risk.fee_reserve_mult
        notional = qty * (D1 if ins.base == "USD" and ins.market == "fx" else edge_px * qr)
        detail["sizing"] = {"equity_usd": eq, "risk_fraction": h.risk_fraction, "risk_usd": money(risk_usd), "stop_distance": stop_dist, "wanted_qty": want,
                            "qty": qty, "notional_usd": money(notional), "cap_usd": sl.cap_usd, "exposure_used_usd": money(inv + res_exp), "cash_available_usd": money(cash),
                            "execution_bound": bound, "fee_reserve_usd": money(fr), **units}
        min_ok = qty >= r.min_qty and qty * edge_px >= r.min_notional and qty > 0
        checks["venue_minimum"] = min_ok
        if not min_ok:
            occupied = (inv + res_exp > 0 or cash < room) and want >= r.min_qty and want * edge_px >= r.min_notional
            return skip("CAPITAL_OCCUPIED" if occupied else "BELOW_VENUE_MINIMUM", fc)
        stop = None
        if stop_dist > 0:
            stop = round_price(q.mid - stop_dist * sig.direction, r.price_tick, "SELL" if sig.direction > 0 else "BUY")
        net_qty = qty * (1 - r.fee_rate) if r.fee_asset == "received" and side == "BUY" and r.accounting == "spot" else qty
        checks["exit_feasible_at_stop"] = sellable(r, net_qty, stop if stop and stop > 0 else q.bid) > 0
        if not checks["exit_feasible_at_stop"]:
            return skip("EXIT_NOT_FEASIBLE", fc)
        # --- costs once, then the edge test ---
        hold_days = max(1, (plan.target_review.date() - sc.session.label).days)
        fin = financing_amount_quote(r, qty * sig.direction, q.mid, hold_days) * qr if r.accounting == "margin" else D0
        cost = {"spread": 2 * r.half_spread_bps / 10000 * notional if q.simulated_spread else (q.ask - q.bid) / q.mid * notional,
                "slippage": 2 * r.slippage_bps / 10000 * notional, "fees": fe + fx, "financing": -fin}
        total = sum(cost.values(), D0)
        edge = (fc.predicted * sig.direction) if fc is not None and fc.predicted is not None else None
        gross = notional * edge if edge is not None else None
        allow = notional * h.uncertainty_allowance_bps / 10000
        net = gross - total if gross is not None else -total
        detail["economics"] = {"forecast_id": fc.forecast_id if fc else None, "forecast_edge": edge, "gross_edge_usd": money(gross) if gross is not None else None,
                               "costs_usd": {k: money(v) for k, v in cost.items()}, "round_trip_cost_usd": money(total), "net_edge_usd": money(net),
                               "uncertainty_allowance_usd": money(allow), "gate_enabled": self.cfg.entry_gate}
        checks["edge_clears_costs"] = gross is not None and net > allow
        if self.cfg.entry_gate and not checks["edge_clears_costs"]:
            return skip("EDGE_BELOW_COST", fc)
        risk = stop_dist * qty * qr if stop_dist > 0 else notional
        return Candidate(sym, cat, sig, reg, fc, base, qty, bound, money((qty * unit_cash + fr) / fund_rate), money(qty * unit_exp + fr), (net / risk).quantize(Decimal("0.00000001")),
                         detail, q, stop, plan)

    def _margin_used(self, sl: str) -> Decimal:
        return sum((self.exposure_of(l.symbol, l.qty) * self.broker.rules(l.symbol).margin_rate for l in self.ledger.lots.values()
                    if l.sleeve_id == sl and l.qty != 0 and self.broker.rules(l.symbol).accounting == "margin"), D0)

    def _admit(self, c: Candidate, sc: Scan) -> None:
        now, r, sig = self.now(), self.broker.rules(c.symbol), c.signal
        h: HorizonConfig = self.cfg.horizons[c.category]
        did, tid = self.next_decision_id(), f"{self.run_id}:T{len(self.trades) + 1:04d}"
        oid, cid = self.om.new_ids()
        expires = sc.at + h.entry_window_bars * timedelta(minutes=30)
        tp = round_price(D(round(sig.take_profit, 10)), r.price_tick, "SELL") if sig.take_profit else None
        fc = c.forecast if c.forecast is not None and c.forecast.predicted is not None else None
        tr = Trade(tid, self.run_id, sc.sleeve_id, c.symbol, c.category.value, sig.strategy, STRATEGY_VERSION, sig.direction, "PLANNED", did, now,
                   sig.thesis, sig.invalidation, c.regime.value, c.qty, expires, c.plan.nominal_target.isoformat(),
                   (c.plan.nominal_target - sc.session.label).days, fc.forecast_id if fc else None, c.baseline.forecast_id if c.baseline else None,
                   c.forecast.reference if c.forecast is not None and c.forecast.reference is not None else c.quote.mid, fc.predicted if fc else None,
                   c.stop_price, abs(c.quote.mid - c.stop_price) if c.stop_price else None, tp, intraday=h.intraday)
        o = Order(oid, cid, self.run_id, sc.sleeve_id, tid, c.symbol, c.category.value, "entry", "BUY" if sig.direction > 0 else "SELL", c.qty, "MARKET",
                  OrderState.INTENT, now, [(tid, c.qty)], None, c.bound, expires, decision_id=did)
        try:
            with self.store.tx():
                self.ledger.admit(o, c.cash, c.exposure, self.exposure_of, self._margin_used(sc.sleeve_id) / self.rate(self.ledger.sleeves[sc.sleeve_id].funding_asset)[0],
                                  now, {"symbol": c.symbol, "category": c.category.value})
                self.decide("ENTER", sig.reason_code, sig.thesis, sym=c.symbol, cat=c.category.value, strategy=sig.strategy, reg=c.regime.value, trade=tid,
                            forecast=tr.forecast_id, scheduled=sc.at, detail=c.detail, did=did)
                self.ledger.save_trade(tr, now, "PLANNED", {
                    "category": tr.category, "strategy": tr.strategy, "direction": tr.direction, "thesis": tr.thesis, "invalidation": tr.invalidation,
                    "budget_usd": self.ledger.sleeves[sc.sleeve_id].cap_usd, "sleeve": sc.sleeve_id, "qty": c.qty, "reserved_cash": c.cash,
                    "entry_window_end": expires, "planned_hold_days": tr.planned_hold_days, "nominal_target": c.plan.nominal_target,
                    "planned_deadline": c.plan.target_review, "planned_hard_limit": c.plan.hard_limit, "stop_price": tr.stop_price, "take_profit": tp,
                    "forecast_id": tr.forecast_id, "forecast_reference": tr.forecast_ref, "forecast_return": tr.forecast_return,
                    "order_time_in_force": "entry window", "chart_interval": "30 minute" if c.category == Category.SHORT else "daily" if c.category == Category.MID else "monthly",
                    "signal_frequency": h.schedule})
        except InsufficientCapital as e:
            self._dn -= 1
            c.detail["capital"] = e.detail
            code = "CAPITAL_OCCUPIED"
            self._skip(c.symbol, c.category, code, sig, c.regime, sc, c.detail, c.forecast)
            return
        self.trades[tid] = self.open[tid] = tr
        self.om.track(o)
        self.put(f"plan:{tid}", {"session": sc.session.label.isoformat(), "decision_at": iso(sc.at)})
        self.om.submit(o)

    def _buy_passive(self, syms: list[str], at: datetime) -> None:
        """Benchmark: buy once with the full allocation at the first review and hold. Same venue rules and costs."""
        by: dict[str, list[str]] = defaultdict(list)
        for x in syms:
            if not any(t.symbol == x for t in self.trades.values()):
                by[self._sleeve_of[x]].append(x)
        for sl, xs in by.items():
            n = len(self.ledger.sleeves[sl].symbols)
            for sym in xs:
                r, q, ins, now = self.broker.rules(sym), self.market.quote(sym), INSTRUMENTS[sym], self.now()
                if q is None or not self.fresh(sym):
                    continue
                qr, bf = self.rate(ins.quote)[0], self.cfg.risk.slippage_bound_bps / 10000
                bound = round_price(q.ask * (1 + bf), r.price_tick, "BUY")
                ue = D1 if ins.base == "USD" and ins.market == "fx" else bound * qr
                budget = self.ledger.sleeves[sl].cap_usd / n
                qty = floor_step(budget * Decimal("0.996") / ue, r.qty_step)
                if qty < r.min_qty or qty * q.ask < r.min_notional:
                    self.decide("SKIP", "BELOW_VENUE_MINIMUM", REASON["BELOW_VENUE_MINIMUM"], sym=sym, cat="BENCH", strategy="passive_hold", scheduled=at)
                    continue
                did, tid = self.next_decision_id(), f"{self.run_id}:T{len(self.trades) + 1:04d}"
                oid, cid = self.om.new_ids()
                tr = Trade(tid, self.run_id, sl, sym, "BENCH", "passive_hold", STRATEGY_VERSION, 1, "PLANNED", did, now, "Benchmark: buy once and hold.",
                           "None. The benchmark never sells.", "n/a", qty, at + timedelta(days=5), "open ended", 0, forecast_ref=q.mid, open_ended=True)
                o = Order(oid, cid, self.run_id, sl, tid, sym, "BENCH", "entry", "BUY", qty, "MARKET", OrderState.INTENT, now, [(tid, qty)], None, None,
                          at + timedelta(days=5), decision_id=did)
                with self.store.tx():
                    x = qty * ue
                    self.ledger.admit(o, money(x * (r.margin_rate if r.accounting == "margin" else 1)), money(x), self.exposure_of, D0, now, {"benchmark": True})
                    self.decide("ENTER", "BENCHMARK", tr.thesis, sym=sym, cat="BENCH", strategy="passive_hold", trade=tid, scheduled=at, did=did)
                    self.ledger.save_trade(tr, now, "PLANNED", {"benchmark": True, "qty": qty})
                self.trades[tid] = self.open[tid] = tr
                self.om.track(o)
                self.om.submit(o)

    # --- managing open trades ------------------------------------------------
    def _dates(self, tr: Trade) -> PlanDates:
        return PlanDates(Category(tr.category), datetime.fromisoformat(tr.anchor_session).date(), datetime.fromisoformat(tr.nominal_target).date(),
                         tr.active_deadline, tr.execution_window_end, tr.hard_limit, "", tr.mandatory_flat)

    def _manage(self, tr: Trade, at: datetime, s: Session) -> None:
        if tr.open_ended or tr.active_deadline is None:
            return
        if tr.exit_requested_at:
            self._exiting.add(tr.trade_id)          # keep trying an unexecuted exit
            return
        if at >= tr.active_deadline:
            self._deadline_review(tr, at, s)
            return
        bad, why, inp = self.signals.thesis(tr, s.index, self.market.bar[tr.symbol])
        net_m, net_l = self.trade_net(tr.trade_id)
        d = {"inputs": inp, "net_marked_usd": net_m, "net_after_exit_costs_usd": net_l, "stop": tr.stop_price, "active_deadline": tr.active_deadline}
        if bad:
            self.request_exit(tr, "THESIS_BROKEN", why, d)
        else:
            self.decide("HOLD", "PLAN_INTACT", "The thesis still holds and the planned exit date has not arrived.", sym=tr.symbol, cat=tr.category,
                        strategy=tr.strategy, trade=tr.trade_id, scheduled=at, detail=d)

    def _lifetime_fns(self, tr: Trade) -> tuple[Callable, Callable]:
        lot, r, ins = self.ledger.lots[tr.trade_id], self.broker.rules(tr.symbol), INSTRUMENTS[tr.symbol]
        qr, q, cash, now = self.rate(ins.quote)[0], self.market.quote(tr.symbol), self.ledger.trade_cash[tr.trade_id], self.now()
        qty, cost, spot = lot.qty, lot.cost_quote, r.accounting == "spot"

        def receipt(px: Decimal) -> Decimal:
            e = exit_estimate(r, q, qty, tr.direction, now, price=px)
            return (e.net_quote + e.residual * px) * qr if spot else (qty * px - cost - e.fee_quote) * qr

        return (lambda px: cash + receipt(px)), receipt

    def _deadline_review(self, tr: Trade, at: datetime, s: Session) -> None:
        """The original review: extend once or exit. Guardrails first, then economics."""
        now, sym, h = self.now(), tr.symbol, self.cfg.horizons[Category(tr.category)]
        r, q, ins = self.broker.rules(sym), self.market.quote(sym), INSTRUMENTS[sym]
        w = extension_window(self.cal(sym), h, self._dates(tr))
        broken, why, inp = self.signals.thesis(tr, s.index, self.market.bar[sym])
        life, receipt = self._lifetime_fns(tr)
        side = "SELL" if tr.direction > 0 else "BUY"
        ex = executable(r, q, side)
        stopped = tr.stop_price is not None and ((q.mid <= tr.stop_price) if tr.direction > 0 else (q.mid >= tr.stop_price))
        guards = {"RISK_EXIT": not (stopped or tr.exit_requested_at), "ENTRY_HALT": self.halted(tr.sleeve_id) is None, "MARKET_CLOSED": self.cal(sym).is_open(now),
                  "MANDATORY_FLAT": tr.mandatory_flat is None, "PRIOR_EXTENSION": tr.extensions == 0, "HARD_LIMIT": w.reason != "HARD_LIMIT",
                  "EXTENSIONS_DISABLED": w.reason != "EXTENSIONS_DISABLED", "REVIEW_LATE": now <= tr.execution_window_end, "THESIS_BROKEN": not broken,
                  "STALE_QUOTE": self.fresh(sym)}
        rid = f"{tr.trade_id}:R{tr.extensions + 1}"
        cont = errs = None
        if w.review is not None and tr.extensions == 0 and tr.mandatory_flat is None:
            cont = self.provider.continuation(sym, h.continuation_horizon, at, w.review, tr.forecast_id, rid)
            errs = self.provider.prior_errors(sym, h.continuation_horizon, tr.direction, at)
            if cont is not None and not self.store.one("SELECT 1 FROM forecasts WHERE forecast_id=?", (cont.forecast_id,)):
                persist_forecast(self.store, self.run_id, self.cfg.mode.value, cont)
        lot = self.ledger.lots[tr.trade_id]
        qr = self.rate(ins.quote)[0]
        days = max(0, (w.review.date() - at.date()).days) if w.review else 0
        fin = financing_amount_quote(r, lot.qty, q.mid, days) * qr if r.accounting == "margin" else D0
        l0, l1 = life(ex), life(ex * Decimal("1.01"))
        slope = (l1 - l0) / (ex * Decimal("0.01"))
        be = round_price(ex - l0 / slope, r.price_tick, "BUY" if tr.direction > 0 else "SELL") if slope else None
        gross = (tr.direction * (ex * abs(lot.qty) - abs(lot.cost_quote)) * qr) if r.accounting == "margin" or lot.qty == tr.entry_qty else \
            (ex - tr.entry_price) * tr.entry_qty * tr.direction * qr
        est = exit_estimate(r, q, lot.qty, tr.direction, now)
        ofc = self.provider.at(sym, h.forecast_horizon, tr.created_at)
        res = evaluate(ExtensionInput(at, tr.direction, abs(lot.qty) * q.mid * qr, tr.forecast_ref / tr.split_ratio, q.mid, ex, life, receipt, est.fee_quote * qr, be, cont, errs,
                                      ofc if ofc and ofc.forecast_id == tr.forecast_id else None, guards, tr.original_deadline, w.review, fin, gross_result_usd=gross),
                       self.cfg.extension)
        res.detail |= {"quote": {"bid": q.bid, "ask": q.ask, "at": q.ts, "source": q.source, "age_s": q.age(now)}, "thesis_inputs": inp, "qty": lot.qty,
                       "stop_price": tr.stop_price, "stop_unchanged": True, "deadline_kind": "original" if tr.extensions == 0 else "revised",
                       "regime": tr.regime}
        if broken and res.reason_code == "THESIS_BROKEN":
            res.reason = f"{res.reason} {why}"
        with self.store.tx():
            self._record_review(tr, at, res, w, rid, cont, lot, sym)
        self._cancel_for_exit(tr)

    def _record_review(self, tr: Trade, at: datetime, res: Any, w: Any, rid: str, cont: Forecast | None, lot: Any, sym: str) -> None:
        """The review, the decision and its consequence are one transaction, so a crash leaves all of them or none."""
        now = self.now()
        self.store.insert("extension_reviews", dict(review_id=rid, run_id=self.run_id, trade_id=tr.trade_id, symbol=sym, category=tr.category, outcome=res.outcome,
                                                    reason_code=res.reason_code, reason=res.reason, eligible=int(res.eligible), detail=res.detail, known_at=iso(now)))
        if res.eligible and w.review is not None and tr.extensions == 0:
            sh = {"review_id": rid, "trade_id": tr.trade_id, "symbol": sym, "dir": tr.direction, "chosen": "EXTEND" if res.extend else "EXIT", "qty": ds(lot.qty),
                  "cost": ds(lot.cost_quote), "cash": ds(self.ledger.trade_cash[tr.trade_id]), "stop": ds(tr.stop_price), "tp": ds(tr.take_profit),
                  "deadline": iso(w.review), "at": iso(at), "fixed": None, "fixed_at": None, "ext": None, "ext_at": None, "worst": None, "fin_day": at.date().isoformat(), "fin": "0"}
            self.shadows[rid] = sh
            self.put(f"shadow:{rid}", sh)
        did = self.decide("EXTEND" if res.extend else "EXIT", res.reason_code, res.reason, sym=sym, cat=tr.category, strategy=tr.strategy, trade=tr.trade_id,
                          forecast=cont.forecast_id if cont else None, scheduled=at, detail={"review_id": rid, "outcome": res.outcome})
        if res.extend:
            old = tr.active_deadline
            tr.extensions += 1
            tr.active_deadline, tr.execution_window_end = w.review, w.window_end
            self.ledger.save_trade(tr, now, "DEADLINE_EXTENDED", {"review_id": rid, "decision_id": did, "from": old, "to": w.review, "original_deadline": tr.original_deadline,
                                                                  "hard_limit": tr.hard_limit, "stop_price": tr.stop_price, "qty": lot.qty})
        else:
            code = {"PRIOR_EXTENSION": "REVISED_DEADLINE", "MANDATORY_FLAT": "MANDATORY_FLAT", "RISK_EXIT": "PROTECTIVE_STOP"}.get(res.reason_code, "PLANNED_DEADLINE")
            self._mark_exit(tr, code, "The planned holding period ended.", {}, decide=False)

    def request_exit(self, tr: Trade, code: str, why: str, detail: dict) -> None:
        if tr.exit_requested_at or tr.status != "OPEN":
            return
        self._mark_exit(tr, code, why, detail, decide=True)
        self._cancel_for_exit(tr)

    def _mark_exit(self, tr: Trade, code: str, why: str, detail: dict, decide: bool) -> None:
        if tr.exit_requested_at or tr.status != "OPEN":
            return
        now = self.now()
        with self.store.tx():
            tr.exit_reason, tr.exit_requested_at = code, now
            if decide:
                self.decide("EXIT", code, why, sym=tr.symbol, cat=tr.category, strategy=tr.strategy, trade=tr.trade_id, scheduled=now, detail=detail)
            self.ledger.save_trade(tr, now, "EXIT_REQUESTED", {"code": code, "why": why, "early": bool(tr.active_deadline and now < tr.active_deadline)})
        self._exiting.add(tr.trade_id)

    def _cancel_for_exit(self, tr: Trade) -> None:
        if tr.exit_requested_at and tr.status == "OPEN":
            for o in self.om.for_trade(tr.trade_id):
                self.om.request_cancel(o, f"replaced by exit: {tr.exit_reason}")
            self.om.drain()

    def _exit_allocations(self, tr: Trade) -> list[tuple[str, Decimal]]:
        """Quantity to sell: this trade first, then residual dust of closed trades in the same allocation and market."""
        r, lot, q = self.broker.rules(tr.symbol), self.ledger.lots.get(tr.trade_id), self.market.quote(tr.symbol)
        if lot is None or lot.qty == 0:
            return []
        pool = [(tr.trade_id, abs(lot.qty))]
        claimed: dict[str, Decimal] = defaultdict(lambda: D0)       # dust already promised to a working order of another trade
        for o in self.om.orders.values():
            if o.open and o.purpose != "entry" and o.trade_id != tr.trade_id:
                left = o.filled_qty
                for tid, v in o.allocations:
                    done = min(v, left)
                    left -= done
                    claimed[tid] += v - done
        for tid in sorted(self._residual):
            x = self.ledger.lots[tid]
            free = abs(x.qty) - claimed[tid]
            if x.symbol == tr.symbol and x.sleeve_id == tr.sleeve_id and x.qty * lot.qty > 0 and free > 0:
                pool.append((tid, free))
        left = sellable(r, sum((v for _, v in pool), D0), q.bid if tr.direction > 0 else q.ask)
        out = []
        for tid, v in pool:
            take = min(v, left)
            if take > 0:
                out.append((tid, take))
                left -= take
        return out

    def _order(self, tr: Trade, purpose: str, typ: str, trigger: Decimal | None, alloc: list[tuple[str, Decimal]], oco: str | None = None) -> Order:
        oid, cid = self.om.new_ids()
        o = Order(oid, cid, self.run_id, tr.sleeve_id, tr.trade_id, tr.symbol, tr.category, purpose, "SELL" if tr.direction > 0 else "BUY",
                  sum((v for _, v in alloc), D0), typ, OrderState.INTENT, self.now(), alloc, trigger, oco_group=oco)
        self.ledger.save_order(o, self.now(), "reducing order, no new funds reserved")
        self.om.track(o)
        return o

    def _sync_protection(self, tr: Trade) -> None:
        """Keep resting protective orders equal to the sellable quantity. Never removes a stop without replacing it."""
        if not self.broker.resting_stops or tr.status != "OPEN" or tr.exit_requested_at or tr.stop_price is None:
            return
        alloc = self._exit_allocations(tr)
        want = sum((v for _, v in alloc), D0)
        live = self.om.for_trade(tr.trade_id, "protect")
        if live and all(o.remaining == want for o in live):
            return
        for o in live:
            self.om.request_cancel(o, "resize protection")
        self.om.drain()
        if want <= 0:
            return
        grp = f"{tr.trade_id}:{self.om._n}" if tr.take_profit else None
        self.om.submit(self._order(tr, "protect", "STOP", tr.stop_price, alloc, grp))
        if tr.take_profit:
            self.om.submit(self._order(tr, "protect", "TAKE_PROFIT", tr.take_profit, alloc, grp))

    def _advance_exits(self) -> None:
        for tid in sorted(self._exiting):
            tr = self.trades[tid]
            if tr.status != "OPEN":
                self._exiting.discard(tid)
                continue
            if self.om.for_trade(tid):
                continue                              # waiting for cancels, or the exit itself is working
            alloc = self._exit_allocations(tr)
            if not alloc:
                self.incident("UNSELLABLE_POSITION", f"{tr.symbol} position is below the venue's minimum order, so the due exit cannot execute.",
                              "The position stays open and the exit is retried at every review.", "A price rise that lifts the position above the minimum.",
                              symbol=tr.symbol, trade_id=tid)
                self._exiting.discard(tid)
                continue
            self.om.submit(self._order(tr, "exit", "MARKET", None, alloc))

    def _expire(self) -> None:
        now = self.now()
        for o in list(self.om.orders.values()):
            if o.purpose == "entry" and o.expires_at and now >= o.expires_at and o.state in (OrderState.ACKNOWLEDGED, OrderState.PARTIALLY_FILLED):
                self.om.request_cancel(o, "entry window closed")
        self.om.drain()

    def _overdue(self) -> None:
        now = self.now()
        for tid, tr in self.open.items():
            if tr.status != "OPEN" or tr.overdue_since or not tr.exit_requested_at:
                continue
            due = max(tr.execution_window_end, tr.exit_requested_at) if tr.exit_reason in ("PLANNED_DEADLINE", "REVISED_DEADLINE", "MANDATORY_FLAT") else \
                tr.exit_requested_at + timedelta(hours=1)
            if now >= due:
                tr.overdue_since = now
                small = not self._exit_allocations(tr)
                self.ledger.save_trade(tr, now, "OVERDUE", {"due": due, "why": "the position is below the venue's minimum order" if small else "the venue was closed, halted or had no quote"})
                self.incident("EXIT_OVERDUE", f"The exit of {tr.symbol} was due by {iso(due)} and has not executed.",
                              "The exit is retried at every review. This is not an extension." if small else "The exit order stays active. This is not an extension.",
                              "A price rise that lifts the position above the venue minimum." if small else "The first valid quote at the venue.", symbol=tr.symbol, trade_id=tid)

    # --- order hooks ---------------------------------------------------------
    def on_fill(self, o: Order, ev: BrokerEvent, effects: list[FillEffect]) -> None:
        for e in effects:
            self._touched.add(e.trade_id)
            tr = self.trades[e.trade_id]
            if o.purpose == "entry" and tr.status in ("PLANNED", "CANCELED"):       # CANCELED: the fill crossed our cancel, so the trade is real
                self.open[tr.trade_id] = tr
                tr.exit_reason = None
                self._anchor(tr, ev.ts)
            elif o.purpose == "entry" and tr.status == "CLOSED":                    # late remainder of an entry whose trade already ended
                tr.status, tr.closed_at = "OPEN", None
                self.open[tr.trade_id] = tr
                self._exiting.add(tr.trade_id)
                self._residual.discard(tr.trade_id)
            elif o.purpose != "entry":
                if e.trade_id == o.trade_id and not tr.exit_requested_at:
                    code = "TARGET_REACHED" if o.type == "TAKE_PROFIT" else "PROTECTIVE_STOP"
                    tr.exit_reason, tr.exit_requested_at = code, ev.ts
                    self.decide("EXIT", code, "The profit target was reached." if o.type == "TAKE_PROFIT" else "Price reached the protective stop.", sym=tr.symbol,
                                cat=tr.category, strategy=tr.strategy, trade=tr.trade_id, detail={"trigger": o.trigger_price, "fill": ev.price})
                lot = self.ledger.lots[e.trade_id]
                if e.trade_id != o.trade_id:
                    if lot.qty == 0:
                        self._residual.discard(e.trade_id)
                    self.ledger.save_trade(tr, ev.ts, "RESIDUAL_SWEPT", {"qty": e.qty, "price": ev.price, "with_order": o.order_id})
                    continue
            self.ledger.save_trade(tr, ev.ts, "FILL", {"purpose": o.purpose, "qty": e.qty, "price": ev.price, "fee_usd": e.fee_usd, "order_id": o.order_id})

    def _anchor(self, tr: Trade, ts: datetime) -> None:
        """Dates are fixed exactly once, at the first fill."""
        tr.status, tr.opened_at = "OPEN", ts
        if tr.open_ended:
            self.ledger.save_trade(tr, ts, "OPENED", {"benchmark": True})
            return
        h, cal = self.cfg.horizons[Category(tr.category)], self.cal(tr.symbol)
        p = self.kv(f"plan:{tr.trade_id}")
        s0 = entry_session(cal, parse_iso(p["decision_at"]), ts, h.entry_window_bars) if p else cal.last_session_opened(ts)
        d = plan_dates(cal, Category(tr.category), h, s0)
        tr.anchor_session, tr.nominal_target = d.anchor_session.isoformat(), d.nominal_target.isoformat()
        tr.original_deadline = tr.active_deadline = d.target_review
        tr.execution_window_end, tr.hard_limit, tr.mandatory_flat = d.execution_window_end, d.hard_limit, d.mandatory_flat
        self.ledger.save_trade(tr, ts, "OPENED", {"anchor_session": tr.anchor_session, "nominal_target": tr.nominal_target, "original_deadline": tr.original_deadline,
                                                  "execution_window_end": tr.execution_window_end, "hard_limit": tr.hard_limit, "hard_reason": d.hard_reason,
                                                  "mandatory_flat": tr.mandatory_flat})

    def on_done(self, o: Order) -> None:
        tr = self.trades.get(o.trade_id)
        if tr is None:
            return
        now = self.now()
        if o.purpose == "entry":
            if tr.status == "PLANNED" and o.filled_qty == 0:
                tr.status = "CANCELED"
                tr.exit_reason = o.reason or o.state.value
                self.open.pop(tr.trade_id, None)
                self.ledger.save_trade(tr, now, "ENTRY_NOT_FILLED", {"state": o.state.value, "why": o.reason})
                self.decide("SKIP", "ENTRY_NOT_FILLED", f"The entry order was not filled: {o.reason or o.state.value.lower()}.", sym=tr.symbol, cat=tr.category,
                            strategy=tr.strategy, trade=tr.trade_id)
            elif tr.status == "OPEN" and not tr.exit_requested_at:
                self._sync_protection(tr)
            return
        lot = self.ledger.lots.get(tr.trade_id)
        if lot is None or tr.status != "OPEN":
            return
        if o.state == OrderState.REJECTED:
            self.incident("EXIT_REJECTED", f"The venue refused an exit order for {tr.symbol}: {o.reason}", "The position stays open and is retried at the next review.",
                          "Venue acceptance.", symbol=tr.symbol, trade_id=tr.trade_id)
            return
        if o.filled_qty > 0 and (lot.qty == 0 or not self._own_sellable(tr)):
            self._close(tr, now)

    def _own_sellable(self, tr: Trade) -> bool:
        lot, q = self.ledger.lots[tr.trade_id], self.market.quote(tr.symbol)
        return sellable(self.broker.rules(tr.symbol), lot.qty, q.bid) > 0

    def _close(self, tr: Trade, ts: datetime) -> None:
        for o in self.om.for_trade(tr.trade_id):
            self.om.request_cancel(o, "position closed")
        lot = self.ledger.lots[tr.trade_id]
        last = self.store.one("SELECT MAX(known_at) FROM fills WHERE run_id=? AND order_id IN (SELECT order_id FROM orders WHERE trade_id=?)", (self.run_id, tr.trade_id))
        tr.status, tr.closed_at = "CLOSED", parse_iso(last[0]) if last and last[0] else ts
        self.open.pop(tr.trade_id, None)
        self._exiting.discard(tr.trade_id)
        if lot.qty != 0:
            self._residual.add(tr.trade_id)
        net = self.trade_net(tr.trade_id)[0]
        self.ledger.save_trade(tr, ts, "CLOSED", {"exit_reason": tr.exit_reason, "net_usd": net, "residual_qty": lot.qty, "late": bool(tr.overdue_since),
                                                  "held_days": round((tr.closed_at - tr.opened_at).total_seconds() / 86400, 4)})
        if tr.overdue_since:
            self.incident("EXIT_OVERDUE", "The overdue exit executed. It was a late venue fill, not an extension.", "", "", symbol=tr.symbol, trade_id=tr.trade_id, status="RESOLVED")
        self.incident("UNSELLABLE_POSITION", "The position was sold.", "", "", symbol=tr.symbol, trade_id=tr.trade_id, status="RESOLVED")
        self.incident("EXIT_REJECTED", "The position was sold.", "", "", symbol=tr.symbol, trade_id=tr.trade_id, status="RESOLVED")
        for rid, sh in list(self.shadows.items()):
            if sh["trade_id"] == tr.trade_id:
                k = "ext" if sh["chosen"] == "EXTEND" else "fixed"
                sh[k], sh[k + "_at"] = ds(net), iso(tr.closed_at)
                self._shadow_done(rid, sh)

    # --- hypothetical alternatives --------------------------------------------
    def _shadow_net(self, sh: dict, px: Decimal) -> Decimal:
        """Lifetime result of the alternative at an executable price, with the venue's own fee and lot rules."""
        r, ins = self.broker.rules(sh["symbol"]), INSTRUMENTS[sh["symbol"]]
        qty, cost, cash, qr = D(sh["qty"]), D(sh["cost"]), D(sh["cash"]) + D(sh["fin"]), self.rate(ins.quote)[0]
        e = exit_estimate(r, self.market.quote(sh["symbol"]), qty, sh["dir"], self.now(), price=px)
        v = (e.net_quote + e.residual * px) if r.accounting == "spot" else (qty * px - cost - e.fee_quote)
        return money(cash + v * qr)

    def _shadow_range(self, closes: list[tuple[str, int]], t: datetime) -> None:
        by = dict(closes)
        for rid, sh in list(self.shadows.items()):
            i = by.get(sh["symbol"])
            if i is None:
                continue
            d, long = self.data[sh["symbol"]], sh["dir"] > 0
            r = self.broker.rules(sh["symbol"])
            if sh["fixed"] is not None:
                w = self._shadow_net(sh, D(float(d.l[i] if long else d.h[i])))
                if sh["worst"] is None or w < D(sh["worst"]):
                    sh["worst"] = ds(w)
            if sh["chosen"] == "EXIT" and sh["ext"] is None and t > parse_iso(sh["at"]):
                if r.accounting == "margin" and self.cal(sh["symbol"]).last_session_opened(t - timedelta(seconds=1)).close == t:
                    s = self.cal(sh["symbol"]).last_session_opened(t - timedelta(seconds=1))
                    m = self.market.quote(sh["symbol"]).mid
                    sh["fin"] = ds(D(sh["fin"]) + financing_amount_quote(r, D(sh["qty"]), m, 3 if s.label.weekday() == 2 else 1) * self.rate(INSTRUMENTS[sh["symbol"]].quote)[0])
                stop = D(sh["stop"]) if sh["stop"] else None
                if stop is not None and ((d.l[i] <= float(stop)) if long else (d.h[i] >= float(stop))):
                    mid = min(D(float(d.o[i])), stop) if long else max(D(float(d.o[i])), stop)
                    f = (r.half_spread_bps + r.slippage_bps) / 10000
                    px = round_price(mid * (1 - f) if long else mid * (1 + f), r.price_tick, "SELL" if long else "BUY")
                    sh["ext"], sh["ext_at"], sh["how"] = ds(self._shadow_net(sh, px)), iso(t), "protective stop inside the extra interval"
                    self._shadow_done(rid, sh)

    def _shadow_open(self, opens: list[tuple[str, int]], t: datetime) -> None:
        syms = {s for s, _ in opens}
        for rid, sh in list(self.shadows.items()):
            if sh["symbol"] not in syms:
                continue
            r = self.broker.rules(sh["symbol"])
            px = executable(r, self.market.quote(sh["symbol"]), "SELL" if sh["dir"] > 0 else "BUY")
            if sh["chosen"] == "EXTEND" and sh["fixed"] is None and t >= parse_iso(sh["at"]):
                sh["fixed"], sh["fixed_at"] = ds(self._shadow_net(sh, px)), iso(self.now())
                self.put(f"shadow:{rid}", sh)
            elif sh["chosen"] == "EXIT" and sh["ext"] is None and t >= parse_iso(sh["deadline"]):
                sh["ext"], sh["ext_at"], sh["how"] = ds(self._shadow_net(sh, px)), iso(self.now()), "revised deadline"
                self._shadow_done(rid, sh)

    def _shadow_done(self, rid: str, sh: dict) -> None:
        if sh["fixed"] is None or sh["ext"] is None:
            self.put(f"shadow:{rid}", sh)
            return
        fixed, ext = D(sh["fixed"]), D(sh["ext"])
        worst = min(D(sh["worst"]), ext) if sh["worst"] is not None else ext
        ex = sh["chosen"] == "EXTEND"
        self.store.insert("extension_outcomes", dict(
            outcome_id=f"{rid}:OUT", review_id=rid, run_id=self.run_id, trade_id=sh["trade_id"], known_at=iso(self.now()),
            detail={"chosen": sh["chosen"], "chosen_net_usd": ds(ext if ex else fixed), "alternative_net_usd": ds(fixed if ex else ext),
                    "alternative_is_hypothetical": True, "exit_on_schedule_net_usd": ds(fixed), "extended_net_usd": ds(ext),
                    "extension_minus_exit_usd": ds(ext - fixed), "chosen_minus_alternative_usd": ds((ext - fixed) if ex else (fixed - ext)),
                    "extra_seconds": int((parse_iso(sh["ext_at"]) - parse_iso(sh["fixed_at"])).total_seconds()),
                    "extra_drawdown_usd": ds(max(D0, fixed - worst)), "alternative_ended_by": sh.get("how", "scheduled exit at the original deadline"),
                    "fixed_at": sh["fixed_at"], "extended_at": sh["ext_at"],
                    "assumptions": "Same quantity, fee schedule, spread and slippage as actual fills."}))
        sh["done"] = True
        self.put(f"shadow:{rid}", sh)
        self.shadows.pop(rid, None)

    # --- snapshots -----------------------------------------------------------
    def snapshot(self, t: datetime, positions: dict[str, Decimal] | None = None) -> dict[str, Decimal]:
        """Consistent valuation of every allocation plus the portfolio, then reconciliation, in one transaction."""
        now = iso(t)
        tot: dict[str, Decimal] = defaultdict(lambda: D0)
        with self.store.tx():
            ages = {s: {"quote_at": iso(q.ts), "source": q.source, "market_open": self.cal(s).is_open(t)} for s in self.cfg.symbols if s in self.data and (q := self.market.quote(s))}
            net_ccy: dict[str, Decimal] = defaultdict(lambda: D0)
            for sl, s in self.ledger.sleeves.items():
                v = self.value(sl)
                v["reserved"] = money(self.ledger.reserved(sl) * self.rate(s.funding_asset)[0])
                v["flows"] = self.ledger.flows[sl]
                trs = [x for x in self.trades.values() if x.sleeve_id == sl]
                v["gross"] = v["equity"] + sum((x.fees_usd + x.spread_cost_usd + x.slippage_cost_usd - x.financing_usd for x in trs), D0)
                for k in v:
                    tot[k] += v[k]
                ccy: dict[str, Decimal] = defaultdict(lambda: D0)
                for l in self.ledger.lots.values():
                    if l.sleeve_id == sl and l.qty != 0:
                        ins, e = INSTRUMENTS[l.symbol], self.exposure_of(l.symbol, l.qty)
                        ccy[ins.base] += e if l.qty > 0 else -e
                        if ins.market == "fx":                    # both legs of one trade: opposite currency exposures, one investment
                            ccy[ins.quote] -= e if l.qty > 0 else -e
                for (x, a), b in self.ledger.bal.items():
                    if x == sl and (b[0] or b[1]):
                        ccy[a] += (b[0] + b[1]) * self.rate(a)[0]
                for a, x in ccy.items():
                    net_ccy[a] += x
                if v["exposure"] > s.cap_usd:
                    self.incident("EXPOSURE_ABOVE_LIMIT", f"{s.name} is worth ${v['exposure']:.4f}, above its ${s.cap_usd} admission limit, because prices rose.",
                                  "Increases are blocked. Nothing is sold because of this alone.", "Exposure at or below the limit.", key=sl)
                else:
                    self.incident("EXPOSURE_ABOVE_LIMIT", "Exposure is back within the limit.", "", "", key=sl, status="RESOLVED")
                self._snap(sl, now, v, {"excess_usd": max(D0, v["exposure"] - s.cap_usd), "margin_used_usd": money(self._margin_used(sl)), "rates": {a: self.rate(a) for (x, a) in self.ledger.bal if x == sl}})
            self._snap(PORTFOLIO, now, tot, {"feeds": ages, "currency_net_usd": {k: money(v) for k, v in sorted(net_ccy.items())},
                                             "currency_note": "Each FX trade is one position: long one currency, short the other. Net amounts are not separate investments."})
            for tid in sorted(set(self.open) | self._touched | self._residual):
                tr = self.trades[tid]
                if tr.status in ("PLANNED", "CANCELED"):
                    continue
                x = self.lot_value(tid)
                m, n = self.trade_net(tid)
                self.store.conn.execute("INSERT OR IGNORE INTO trade_marks VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                    self.run_id, tid, tr.category, now, ds(x["qty"]), ds(x.get("mid", D0)), ds(x["marked"]), ds(m) if tr.status == "CLOSED" else ds(self._realized(tr)), ds(m), ds(n),
                    dumps({"exec": x.get("exec"), "exit_fee_usd": x.get("exit_fee"), "exposure_usd": x["exposure"], "residual_usd": x["residual"]})))
            self._touched.clear()
            p = positions if positions is not None else self.broker.positions() if self.sim else None
            problems = self.ledger.reconcile(t, p)
            if problems:
                self.incident("RECONCILIATION_MISMATCH", "; ".join(problems)[:400], "New entries are blocked. Exits continue.",
                              "The next check in which ledger and venue agree, or a manual review.", key="ledger")
            else:
                self.incident("RECONCILIATION_MISMATCH", "Ledger and venue agree again.", "", "", key="ledger", status="RESOLVED")
            for s, a in ages.items():
                self.store.conn.execute("INSERT OR REPLACE INTO feed_status VALUES(?,?,?,?,?,?)", (
                    self.run_id, s, a["quote_at"], iso(from_epoch(int(self.data[s].cl[self.market.bar[s]]))) if self.market.bar.get(s, -1) >= 0 else None,
                    "OK" if self.fresh(s) else ("CLOSED" if not a["market_open"] else "STALE"), dumps(a)))
        return tot

    def _realized(self, tr: Trade) -> Decimal:
        """Result already locked in by partial exits, fees, financing and income of a still open trade."""
        if tr.exit_qty == 0:
            return money(-tr.fees_usd + tr.financing_usd + tr.dividends_usd)
        lot = self.ledger.lots[tr.trade_id]
        qr = self.rate(INSTRUMENTS[tr.symbol].quote)[0]
        return money(self.ledger.trade_cash[tr.trade_id] + (abs(lot.cost_quote) * qr if self.broker.rules(tr.symbol).accounting == "spot" else D0))

    def _snap(self, sl: str, now: str, v: dict[str, Decimal], detail: dict) -> None:
        self.store.insert("snapshots", dict(
            run_id=self.run_id, sleeve_id=sl, known_at=now, cash_usd=ds(v["cash"]), settled_usd=ds(v["settled"]), unsettled_usd=ds(v["unsettled"]), reserved_usd=ds(v["reserved"]),
            inventory_usd=ds(v["inventory"]), residual_usd=ds(v["residual"]), exposure_usd=ds(v["exposure"]), equity_usd=ds(v["equity"]), nlv_usd=ds(v["nlv"]),
            flows_usd=ds(v["flows"]), gross_equity_usd=ds(v["gross"]), detail=detail))

    def finish(self, t: datetime) -> None:
        """Final snapshot. Open positions stay open and are marked, never force closed."""
        with self.store.tx():
            self.snapshot(t)
            for x in getattr(self.provider, "linked", []):
                if x.score_status and x.scored_at <= t and not self.store.one("SELECT 1 FROM forecast_scores WHERE forecast_id=?", (x.forecast_id,)):
                    if self.store.one("SELECT 1 FROM forecasts WHERE forecast_id=? AND book_id=?", (x.forecast_id, self.run_id)):
                        persist_score(self.store, self.run_id, x)
            self.store.conn.execute("UPDATE runs SET status=? WHERE run_id=?", (f"complete through {iso(t)}", self.run_id))


# ---------------------------------------------------------------------------------------------------------------------
def make_sleeves(cfg: RunConfig) -> list[Sleeve]:
    """Funded allocations of a profile. Unavailable instruments keep their own unfunded entry in the manifest."""
    amt = cfg.base_budget_usd * cfg.multiplier
    fund = {"equity": "USD", "crypto": "USDT", "fx": "USD"}
    if cfg.profile == ProfileName.PER_INSTRUMENT:
        return [Sleeve(s.replace("/", "").replace("_", ""), s, INSTRUMENTS[s].market, (s,), fund[INSTRUMENTS[s].market], amt, amt) for s in cfg.symbols]
    out = []
    for m, name in (("equity", "All equities"), ("crypto", "All spot crypto"), ("fx", "All FX")):
        syms = tuple(s for s in cfg.symbols if INSTRUMENTS[s].market == m)
        if syms:
            out.append(Sleeve(m.upper(), name, m, syms, fund[m], amt, amt))
    return out


def register_run(store: Store, cfg: RunConfig, run_id: str, start: datetime, *, experiment: str | None = None, manifest: dict | None = None,
                 rules: dict[str, VenueRules] | None = None, book_id: str | None = None, assumptions: dict | None = None, fingerprint: str = "") -> None:
    """Create the run, its funded allocations and the venue rules in force, before anything can trade."""
    from . import ENGINE_VERSION
    with store.tx():
        store.insert("runs", dict(run_id=run_id, label=cfg.label, mode=cfg.mode.value, profile=cfg.profile.value, multiplier=ds(cfg.multiplier),
                                  is_comparison=int(cfg.is_comparison), synthetic=int(cfg.synthetic), experiment=experiment, config_hash=cfg.config_hash,
                                  config=cfg.model_dump_json(), engine_version=ENGINE_VERSION, code_fingerprint=fingerprint, data_manifest=manifest or {},
                                  assumptions=assumptions or {}, book_id=book_id, seed=cfg.seed, started_at=iso(start), known_at=iso(start), status="running"))
        for s, r in (rules or {}).items():
            store.insert("venue_rules", dict(run_id=run_id, symbol=s, venue=r.venue, effective_from=r.effective_from, source=r.source, doc=r.doc(), known_at=iso(start)))
        led = Ledger(store, run_id, lambda a: (cfg.costs.usd_usdt_rate, cfg.costs.usd_usdt_source) if a == "USDT" else (D1, "identity"))
        for sl in make_sleeves(cfg):
            led.add_sleeve(sl)
            led.fund(sl, start, cfg.costs.usd_usdt_rate, cfg.costs.usd_usdt_cost, cfg.costs.usd_usdt_source)


_ = (field, UTC)

"""Economic event journal, balances, strategy lots, reservations and reconciliation.

Ownership rule: every cash entry and quantity entry names its run, sleeve and, when a trade caused it, the trade.
Reserved cash is a claim on settled cash and is still part of total cash, so it is never added to equity.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from .config import INSTRUMENTS
from .db import Store
from .models import BrokerEvent, Order, OrderState, Trade, VenueRules, to_doc
from .util import D, D0, ds, dumps, iso, money, parse_iso

Rate = Callable[[str], tuple[Decimal, str]]     # asset -> (USD per unit, source)


class InsufficientCapital(RuntimeError):
    def __init__(self, code: str, detail: dict[str, Any]):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


@dataclass
class Sleeve:
    sleeve_id: str
    name: str
    market: str
    symbols: tuple[str, ...]
    funding_asset: str
    initial_usd: Decimal
    cap_usd: Decimal


@dataclass
class Lot:
    trade_id: str
    sleeve_id: str
    symbol: str
    category: str
    qty: Decimal = D0           # signed
    cost_quote: Decimal = D0    # signed, quantity times entry price


@dataclass
class FillEffect:
    trade_id: str
    qty: Decimal
    fee_usd: Decimal
    realized_usd: Decimal = D0


class Ledger:
    def __init__(self, store: Store, run_id: str, rate: Rate):
        self.store, self.run_id, self.rate = store, run_id, rate
        self.sleeves: dict[str, Sleeve] = {}
        self.bal: dict[tuple[str, str], list[Decimal]] = {}
        self.lots: dict[str, Lot] = {}
        self.pending_settlement: list[dict[str, Any]] = []
        self.trade_cash: dict[str, Decimal] = defaultdict(lambda: D0)     # USD cash attributable to each trade
        self.flows: dict[str, Decimal] = defaultdict(lambda: D0)          # external flows after funding, USD
        self.version = 0
        self._n = 0
        self._audit = {"cash": defaultdict(lambda: D0), "qty": defaultdict(lambda: D0), "cid": 0, "qid": 0}
        self._load()

    # --- state ---------------------------------------------------------------
    def _load(self) -> None:
        s = self.store
        for r in s.all("SELECT * FROM sleeves WHERE run_id=?", (self.run_id,)):
            self.sleeves[r["sleeve_id"]] = Sleeve(r["sleeve_id"], r["name"], r["market"], tuple(json.loads(r["symbols"])),
                                                  r["funding_asset"], D(r["initial_usd"]), D(r["cap_usd"]))
        self.reload_projections()
        for r in s.all("SELECT trade_id, sleeve_id, kind, amount, usd_rate FROM cash_entries WHERE run_id=?", (self.run_id,)):
            if r["trade_id"] and r["kind"] != "settlement":
                self.trade_cash[r["trade_id"]] += D(r["amount"]) * D(r["usd_rate"])
            if r["kind"] == "external_flow":
                self.flows[r["sleeve_id"]] += D(r["amount"]) * D(r["usd_rate"])
        self._n = s.one("SELECT COUNT(*) FROM journal WHERE run_id=?", (self.run_id,))[0]
        done: set[int] = set()
        for r in s.all("SELECT payload FROM journal WHERE run_id=? AND event_type='SETTLEMENT'", (self.run_id,)):
            done.update(json.loads(r[0])["entry_ids"])
        self.pending_settlement = [
            {"id": r["entry_id"], "sleeve": r["sleeve_id"], "asset": r["asset"], "amount": D(r["amount"]),
             "at": parse_iso(r["settles_at"])}
            for r in s.all("SELECT * FROM cash_entries WHERE run_id=? AND bucket='unsettled' AND settles_at IS NOT NULL",
                           (self.run_id,)) if r["entry_id"] not in done]

    def reload_projections(self) -> None:
        self.bal = {(r["sleeve_id"], r["asset"]): [D(r["settled"]), D(r["unsettled"])]
                    for r in self.store.all("SELECT * FROM balances WHERE run_id=?", (self.run_id,))}
        self.lots = {r["trade_id"]: Lot(r["trade_id"], r["sleeve_id"], r["symbol"], r["category"], D(r["qty"]),
                                        D(r["cost_quote"]))
                     for r in self.store.all("SELECT * FROM lots WHERE run_id=?", (self.run_id,))}

    def add_sleeve(self, s: Sleeve) -> None:
        self.store.insert("sleeves", dict(run_id=self.run_id, sleeve_id=s.sleeve_id, name=s.name, market=s.market,
                                          symbols=dumps(list(s.symbols)), funding_asset=s.funding_asset,
                                          initial_usd=ds(s.initial_usd), cap_usd=ds(s.cap_usd)))
        self.sleeves[s.sleeve_id] = s

    # --- primitive postings --------------------------------------------------
    def event(self, etype: str, ts: datetime, payload: dict[str, Any], *, sleeve: str | None = None,
              trade: str | None = None, order: str | None = None, fill: str | None = None,
              decision: str | None = None) -> str:
        self._n += 1
        eid = f"{self.run_id}:E{self._n:06d}"
        self.store.insert("journal", dict(event_id=eid, run_id=self.run_id, sleeve_id=sleeve, event_type=etype,
                                          trade_id=trade, order_id=order, fill_id=fill, decision_id=decision,
                                          payload=dumps(payload), known_at=iso(ts)))
        return eid

    def cash(self, eid: str, sleeve: str, asset: str, amount: Decimal, kind: str, ts: datetime, *,
             trade: str | None = None, category: str | None = None, bucket: str = "settled",
             settles_at: datetime | None = None, rate: tuple[Decimal, str] | None = None) -> int:
        r, src = rate or self.rate(asset)
        rid = self.store.insert("cash_entries", dict(
            event_id=eid, run_id=self.run_id, sleeve_id=sleeve, trade_id=trade, category=category, asset=asset,
            amount=ds(amount), bucket=bucket, settles_at=iso(settles_at) if settles_at else None, kind=kind,
            usd_rate=ds(r), rate_source=src, known_at=iso(ts)))
        self.version += 1
        if trade and kind != "settlement":
            self.trade_cash[trade] += amount * r
        if kind == "external_flow":
            self.flows[sleeve] += amount * r
        b = self.bal.setdefault((sleeve, asset), [D0, D0])
        b[0 if bucket == "settled" else 1] += amount
        self.store.conn.execute(
            "INSERT INTO balances VALUES(?,?,?,?,?) ON CONFLICT(run_id,sleeve_id,asset) "
            "DO UPDATE SET settled=excluded.settled, unsettled=excluded.unsettled",
            (self.run_id, sleeve, asset, ds(b[0]), ds(b[1])))
        if settles_at and bucket == "unsettled":
            self.pending_settlement.append({"id": rid, "sleeve": sleeve, "asset": asset, "amount": amount, "at": settles_at})
        return rid

    def move_qty(self, eid: str, lot: Lot, qty: Decimal, cost: Decimal, kind: str, ts: datetime) -> None:
        self.version += 1
        lot.qty += qty
        lot.cost_quote += cost
        self.lots[lot.trade_id] = lot
        self.store.insert("qty_entries", dict(event_id=eid, run_id=self.run_id, sleeve_id=lot.sleeve_id,
                                              trade_id=lot.trade_id, symbol=lot.symbol, qty=ds(qty), cost_quote=ds(cost),
                                              kind=kind, known_at=iso(ts)))
        self.store.conn.execute(
            "INSERT INTO lots VALUES(?,?,?,?,?,?,?) ON CONFLICT(trade_id) DO UPDATE SET qty=excluded.qty, "
            "cost_quote=excluded.cost_quote",
            (lot.trade_id, self.run_id, lot.sleeve_id, lot.symbol, lot.category, ds(lot.qty), ds(lot.cost_quote)))

    # --- funding -------------------------------------------------------------
    def fund(self, sleeve: Sleeve, ts: datetime, usdt_rate: Decimal, usdt_cost: Decimal, source: str) -> None:
        eid = self.event("FUNDING", ts, {"usd": sleeve.initial_usd, "note": "simulated initial capital"},
                         sleeve=sleeve.sleeve_id)
        self.cash(eid, sleeve.sleeve_id, "USD", sleeve.initial_usd, "initial_capital", ts, rate=(D(1), "identity"))
        if sleeve.funding_asset == "USDT":
            net = sleeve.initial_usd - usdt_cost
            got = money(net / usdt_rate)
            eid = self.event("CONVERSION", ts, {"from": "USD", "to": "USDT", "usd_in": sleeve.initial_usd,
                                                "usdt_out": got, "usd_per_usdt": usdt_rate, "cost_usd": usdt_cost,
                                                "source": source}, sleeve=sleeve.sleeve_id)
            self.cash(eid, sleeve.sleeve_id, "USD", -net, "conversion", ts, rate=(D(1), "identity"))
            if usdt_cost:
                self.cash(eid, sleeve.sleeve_id, "USD", -usdt_cost, "conversion_cost", ts, rate=(D(1), "identity"))
            self.cash(eid, sleeve.sleeve_id, "USDT", got, "conversion", ts, rate=(usdt_rate, source))

    def external_flow(self, sleeve_id: str, asset: str, amount: Decimal, ts: datetime, note: str) -> None:
        eid = self.event("EXTERNAL_FLOW", ts, {"asset": asset, "amount": amount, "note": note}, sleeve=sleeve_id)
        self.cash(eid, sleeve_id, asset, amount, "external_flow", ts)

    # --- admission -----------------------------------------------------------
    def available(self, sleeve_id: str) -> tuple[Decimal, Decimal, Decimal]:
        """(settled, reserved cash, active exposure reservations in USD), read from the database."""
        s = self.sleeves[sleeve_id]
        row = self.store.one("SELECT settled FROM balances WHERE run_id=? AND sleeve_id=? AND asset=?",
                             (self.run_id, sleeve_id, s.funding_asset))
        settled = D(row[0]) if row else D0
        rc = rx = D0
        for r in self.store.all("SELECT cash_amount, exposure_usd FROM reservations WHERE run_id=? AND sleeve_id=? "
                                "AND status='active'", (self.run_id, sleeve_id)):
            rc += D(r[0])
            rx += D(r[1])
        return settled, rc, rx

    def admit(self, order: Order, cash_amount: Decimal, exposure_usd: Decimal,
              exposure_of: Callable[[str, Decimal], Decimal], margin_used: Decimal, ts: datetime,
              detail: dict[str, Any]) -> None:
        """Check the admission limit and buying power, reserve funds and persist the intent in one transaction."""
        with self.store.tx():
            sl = self.sleeves[order.sleeve_id]
            settled, reserved_cash, reserved_exp = self.available(order.sleeve_id)
            inv = sum((exposure_of(r["symbol"], D(r["qty"])) for r in self.store.all(
                "SELECT symbol, qty FROM lots WHERE run_id=? AND sleeve_id=?", (self.run_id, order.sleeve_id))), D0)
            facts = {"cap_usd": sl.cap_usd, "inventory_exposure_usd": inv, "open_order_exposure_usd": reserved_exp,
                     "new_exposure_usd": exposure_usd, "settled_cash": settled, "reserved_cash": reserved_cash,
                     "margin_used": margin_used, "new_cash": cash_amount}
            if inv + reserved_exp + exposure_usd > sl.cap_usd:
                raise InsufficientCapital("EXPOSURE_CAP", facts)
            if settled - reserved_cash - margin_used < cash_amount:
                raise InsufficientCapital("INSUFFICIENT_SETTLED_CASH", facts)
            self.store.insert("reservations", dict(order_id=order.order_id, run_id=self.run_id, sleeve_id=order.sleeve_id,
                                                   asset=sl.funding_asset, cash_amount=ds(cash_amount),
                                                   exposure_usd=ds(exposure_usd), status="active"))
            self.event("RESERVE", ts, {**facts, **detail}, sleeve=order.sleeve_id, trade=order.trade_id,
                       order=order.order_id, decision=order.decision_id)
            self.save_order(order, ts, "intent persisted with reservation")

    def release(self, order: Order, ts: datetime, why: str, fraction_left: Decimal | None = None) -> None:
        """Release a reservation, or shrink it to the unfilled fraction."""
        r = self.store.one("SELECT * FROM reservations WHERE order_id=? AND status='active'", (order.order_id,))
        if r is None:
            return
        if fraction_left is not None and fraction_left > 0:
            full = json.loads(self.store.one("SELECT payload FROM journal WHERE order_id=? AND event_type='RESERVE'",
                                             (order.order_id,))[0])
            c, e = D(full["new_cash"]) * fraction_left, D(full["new_exposure_usd"]) * fraction_left
            self.store.conn.execute("UPDATE reservations SET cash_amount=?, exposure_usd=? WHERE order_id=?",
                                    (ds(c), ds(e), order.order_id))
        else:
            c = e = D0
            self.store.conn.execute("UPDATE reservations SET status='released', cash_amount='0', exposure_usd='0' "
                                    "WHERE order_id=?", (order.order_id,))
        self.event("RELEASE", ts, {"why": why, "cash_left": c, "exposure_left": e}, sleeve=order.sleeve_id,
                   trade=order.trade_id, order=order.order_id)

    def reserved(self, sleeve_id: str) -> Decimal:
        return sum((D(r[0]) for r in self.store.all(
            "SELECT cash_amount FROM reservations WHERE run_id=? AND sleeve_id=? AND status='active'",
            (self.run_id, sleeve_id))), D0)

    # --- orders and trades ---------------------------------------------------
    def save_order(self, o: Order, ts: datetime, note: str = "", extra: dict[str, Any] | None = None) -> None:
        self.store.conn.execute(
            "INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET state=excluded.state, "
            "doc=excluded.doc",
            (o.order_id, o.client_order_id, self.run_id, o.sleeve_id, o.trade_id, o.symbol, o.category, o.purpose,
             o.state.value, dumps(to_doc(o)), iso(ts)))
        self.store.insert("order_events", dict(run_id=self.run_id, order_id=o.order_id, state=o.state.value,
                                               payload=dumps({"note": note, "filled": o.filled_qty, "qty": o.qty,
                                                              "purpose": o.purpose, "side": o.side, "symbol": o.symbol,
                                                              "trade_id": o.trade_id, "type": o.type,
                                                              "trigger": o.trigger_price, **(extra or {})}),
                                               known_at=iso(ts)))

    def save_trade(self, t: Trade, ts: datetime, event: str | None = None, payload: dict[str, Any] | None = None) -> None:
        self.store.conn.execute(
            "INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(trade_id) DO UPDATE SET status=excluded.status, "
            "doc=excluded.doc",
            (t.trade_id, self.run_id, t.sleeve_id, t.symbol, t.category, t.strategy, t.direction, t.status,
             dumps(to_doc(t)), iso(t.created_at)))
        if event:
            self.store.insert("trade_events", dict(run_id=self.run_id, trade_id=t.trade_id, event=event,
                                                   payload=dumps(payload or {}), known_at=iso(ts)))

    # --- fills ---------------------------------------------------------------
    def allocate(self, order: Order, qty: Decimal) -> list[tuple[str, Decimal]]:
        """Split a fill over the order's predeclared allocations, first in list first."""
        done, out, left = order.filled_qty, [], qty
        for trade_id, q in order.allocations:
            skip = min(done, q)
            done -= skip
            take = min(q - skip, left)
            if take > 0:
                out.append((trade_id, take))
                left -= take
        if left > 0:
            raise ValueError(f"fill of {qty} exceeds allocations of {order.order_id}")
        return out

    def post_fill(self, order: Order, ev: BrokerEvent, trades: dict[str, Trade], rules: VenueRules,
                  settles_at: datetime | None) -> list[FillEffect]:
        """Account one execution exactly once. Returns [] when the execution was already booked."""
        ts, ins = ev.ts, INSTRUMENTS[order.symbol]
        key = ev.exec_id or f"{order.client_order_id}#{order.filled_qty}"
        with self.store.tx():
            if self.store.one("SELECT 1 FROM fills WHERE run_id=? AND exec_key=?", (self.run_id, key)):
                return []
            alloc = self.allocate(order, ev.qty)
            n = self.store.one("SELECT COUNT(*) FROM fills WHERE order_id=?", (order.order_id,))[0]
            fid = f"{order.order_id}:F{n + 1}"
            qrate, qsrc = self.rate(ins.quote)
            frate = ev.price * qrate if ev.fee_asset == ins.base and ev.fee_asset != "USD" else self.rate(ev.fee_asset)[0] \
                if ev.fee_asset else D0
            signed = 1 if order.side == "BUY" else -1
            detail = {"mid": ev.mid, "half_spread": ev.half_spread, "slippage": ev.slippage, "quote_usd_rate": qrate,
                      "fee_usd": money(ev.fee * frate), "spread_usd": money(ev.half_spread * ev.qty * qrate),
                      "slippage_usd": money(ev.slippage * ev.qty * qrate), "purpose": order.purpose,
                      "trade_id": order.trade_id, "category": order.category, "reason": ev.reason,
                      "broker_order_id": ev.broker_order_id, "recorded_at": ts}
            self.store.insert("fills", dict(fill_id=fid, exec_key=key, run_id=self.run_id, sleeve_id=order.sleeve_id,
                                            order_id=order.order_id, symbol=order.symbol, side=order.side, qty=ds(ev.qty),
                                            price=ds(ev.price), fee=ds(ev.fee), fee_asset=ev.fee_asset or ins.quote,
                                            allocations=dumps([[t, ds(q)] for t, q in alloc]), detail=dumps(detail),
                                            known_at=iso(ts)))
            eid = self.event("FILL", ts, {"symbol": order.symbol, "side": order.side, "qty": ev.qty, "price": ev.price,
                                          "fee": ev.fee, "fee_asset": ev.fee_asset, "allocations": alloc},
                             sleeve=order.sleeve_id, trade=order.trade_id, order=order.order_id, fill=fid,
                             decision=order.decision_id)
            effects = []
            for trade_id, q in alloc:
                t = trades[trade_id]
                share = q / ev.qty
                lot = self.lots.get(trade_id) or Lot(trade_id, order.sleeve_id, order.symbol, t.category)
                opening = order.purpose == "entry"
                fee = ev.fee * share
                fee_usd = money(fee * frate)
                eff = FillEffect(trade_id, q, fee_usd)
                kw = dict(trade=trade_id, category=t.category)
                bucket, sa = ("unsettled", settles_at) if (settles_at and order.side == "SELL") else ("settled", None)
                if rules.accounting == "spot":
                    principal = money(q * ev.price) * -signed
                    self.cash(eid, order.sleeve_id, ins.quote, principal, "trade_principal", ts, bucket=bucket,
                              settles_at=sa, rate=(qrate, qsrc), **kw)
                    if opening:
                        self.move_qty(eid, lot, q * signed, q * ev.price * signed, "buy", ts)
                    else:
                        self.move_qty(eid, lot, q * signed, self._released_cost(lot, q), "sell", ts)
                else:
                    if opening:
                        self.move_qty(eid, lot, q * signed, q * ev.price * signed, "open", ts)
                    else:
                        rel = self._released_cost(lot, q)            # sign opposite to lot cost
                        pnl_quote = -(q * signed * ev.price) + rel   # proceeds of the closed part minus its cost
                        self.move_qty(eid, lot, q * signed, rel, "close", ts)
                        venue_rate = ev.rate_gain if pnl_quote >= 0 else ev.rate_loss
                        crate, csrc = (venue_rate, "venue conversion factor") if venue_rate is not None else (qrate, qsrc)
                        pnl_usd = (pnl_quote * crate).quantize(rules.accounting_quantum)
                        eff.realized_usd = pnl_usd
                        self.cash(eid, order.sleeve_id, "USD", pnl_usd, "fx_realized", ts, rate=(D(1), "identity"), **kw)
                        self.event("FX_CONVERSION", ts, {"pnl_quote": pnl_quote, "quote": ins.quote, "usd_rate": crate,
                                                         "source": csrc, "pnl_usd": pnl_usd}, sleeve=order.sleeve_id,
                                   trade=trade_id, fill=fid)
                if fee:
                    if ev.fee_asset == ins.base and rules.accounting == "spot":
                        self.move_qty(eid, lot, -fee, D0, "fee_in_kind", ts)
                    else:
                        fb, fs = (bucket, sa) if ev.fee_asset == ins.quote else ("settled", None)
                        if ev.fee_asset not in (ins.quote, "USD"):
                            self._reimburse_fee(eid, order, ev.fee_asset, fee, frate, ts, kw)
                        self.cash(eid, order.sleeve_id, ev.fee_asset, -(money(fee) if ev.fee_asset in ("USD", "USDT") else fee),
                                  "fee", ts, bucket=fb, settles_at=fs, **kw)
                if opening:
                    t.entry_qty += q
                    t.entry_value_quote += q * ev.price
                else:
                    t.exit_qty += q
                    t.exit_value_quote += q * ev.price
                t.fees_usd += fee_usd
                t.spread_cost_usd += money(ev.half_spread * q * qrate)
                t.slippage_cost_usd += money(ev.slippage * q * qrate)
                effects.append(eff)
            total = order.filled_qty + ev.qty
            order.avg_price = (order.avg_price * order.filled_qty + ev.price * ev.qty) / total
            order.filled_qty = total
            return effects

    def correct_price(self, exec_key: str, price: Decimal, ts: datetime, order: Order, trades: dict[str, Trade], rules: VenueRules, ref: str) -> bool:
        """The venue changed the price of a booked execution. The first record stays; the difference is a new entry. Once per ref."""
        f = self.store.one("SELECT * FROM fills WHERE run_id=? AND exec_key=?", (self.run_id, exec_key))
        if f is None or self.store.one("SELECT 1 FROM journal WHERE run_id=? AND event_type='FILL_CORRECTION' AND payload LIKE ?", (self.run_id, f'%"ref":"{ref}"%')):
            return False
        prev = self.store.all("SELECT payload FROM journal WHERE run_id=? AND event_type='FILL_CORRECTION' AND fill_id=? ORDER BY seq", (self.run_id, f["fill_id"]))
        old = D(json.loads(prev[-1][0])["new_price"]) if prev else D(f["price"])
        ins, opening, buy = INSTRUMENTS[f["symbol"]], order.purpose == "entry", f["side"] == "BUY"
        with self.store.tx():
            eid = self.event("FILL_CORRECTION", ts, {"ref": ref, "exec_key": exec_key, "old_price": old, "new_price": price}, sleeve=f["sleeve_id"],
                             trade=order.trade_id, order=order.order_id, fill=f["fill_id"])
            for tid, q in json.loads(f["allocations"]):
                t, lot, diff = trades[tid], self.lots[tid], D(q) * (price - old)
                sign = -1 if buy else 1
                if opening and lot.qty != 0 and lot.qty != t.entry_qty * t.direction and rules.accounting == "margin":
                    raise ValueError("correction of a partly closed margin entry needs manual review")
                if rules.accounting == "spot" or not opening or lot.qty == 0:
                    asset = ins.quote if rules.accounting == "spot" else "USD"
                    amt = money(diff * sign) if rules.accounting == "spot" else (diff * sign * self.rate(ins.quote)[0]).quantize(rules.accounting_quantum)
                    self.cash(eid, f["sleeve_id"], asset, amt, "fill_correction", ts, trade=tid, category=t.category)
                if opening and lot.qty != 0:
                    self.move_qty(eid, lot, D0, diff if buy else -diff, "cost_correction", ts)
                if opening:
                    t.entry_value_quote += diff
                else:
                    t.exit_value_quote += diff
                self.save_trade(t, ts, "FILL_CORRECTED", {"old_price": old, "new_price": price, "qty": q, "ref": ref, "side": "entry" if opening else "exit"})
        return True

    def _reimburse_fee(self, eid: str, order: Order, asset: str, fee: Decimal, frate: Decimal, ts: datetime, kw: dict[str, Any]) -> None:
        """The venue took a third asset. The allocation owns none, so it buys the amount at the recorded rate instead of owing it."""
        have = self.bal.get((order.sleeve_id, asset), [D0, D0])[0]
        need = fee - have
        if need <= 0:
            return
        fund = self.sleeves[order.sleeve_id].funding_asset
        r, src = self.rate(fund)
        self.cash(eid, order.sleeve_id, fund, -money(need * frate / r), "fee_asset_purchase", ts, rate=(r, src), **kw)
        self.cash(eid, order.sleeve_id, asset, need, "fee_asset_purchase", ts, **kw)

    @staticmethod
    def _released_cost(lot: Lot, q: Decimal) -> Decimal:
        if lot.qty == 0:
            return D0
        return -lot.cost_quote * min(D(1), q / abs(lot.qty))

    # --- settlement, financing and corporate actions --------------------------
    def settle(self, ts: datetime) -> None:
        due = [p for p in self.pending_settlement if p["at"] <= ts]
        if not due:
            return
        with self.store.tx():
            self.pending_settlement = [p for p in self.pending_settlement if p["at"] > ts]
            groups: dict[tuple[str, str], list] = defaultdict(list)
            for p in due:
                groups[(p["sleeve"], p["asset"])].append(p)
            for (sl, asset), ps in groups.items():
                amt = sum((p["amount"] for p in ps), D0)
                eid = self.event("SETTLEMENT", ts, {"entry_ids": [p["id"] for p in ps], "amount": amt, "asset": asset},
                                 sleeve=sl)
                self.cash(eid, sl, asset, -amt, "settlement", ts, bucket="unsettled")
                self.cash(eid, sl, asset, amt, "settlement", ts)

    def financing(self, t: Trade, usd: Decimal, ts: datetime, detail: dict[str, Any]) -> None:
        with self.store.tx():
            eid = self.event("FINANCING", ts, {"usd": usd, **detail}, sleeve=t.sleeve_id, trade=t.trade_id)
            self.cash(eid, t.sleeve_id, "USD", usd, "financing", ts, trade=t.trade_id, category=t.category,
                      rate=(D(1), "identity"))
            t.financing_usd += usd
            self.save_trade(t, ts)

    def dividend(self, t: Trade, amount: Decimal, ts: datetime, detail: dict[str, Any]) -> None:
        with self.store.tx():
            eid = self.event("DIVIDEND", ts, {"amount": amount, **detail}, sleeve=t.sleeve_id, trade=t.trade_id)
            self.cash(eid, t.sleeve_id, "USD", amount, "dividend", ts, trade=t.trade_id, category=t.category)
            t.dividends_usd += amount

    def split(self, t: Trade, ratio: Decimal, ts: datetime, detail: dict[str, Any]) -> None:
        """Quantity changes, total cost does not, so a split creates no profit."""
        lot = self.lots[t.trade_id]
        with self.store.tx():
            eid = self.event("SPLIT", ts, {"ratio": ratio, **detail}, sleeve=t.sleeve_id, trade=t.trade_id)
            self.move_qty(eid, lot, lot.qty * (ratio - 1), D0, "split", ts)

    # --- reconciliation ------------------------------------------------------
    def reconcile(self, ts: datetime, broker_positions: dict[str, Decimal] | None = None,
                  record: bool = True) -> list[str]:
        """Replay entries added since the last check and compare with projections, lots and the broker."""
        problems: list[str] = []
        a = self._audit
        for r in self.store.all("SELECT entry_id,sleeve_id,asset,amount,bucket FROM cash_entries WHERE entry_id>? AND run_id=? "
                                "ORDER BY entry_id", (a["cid"], self.run_id)):
            a["cash"][(r[1], r[2], r[4])] += D(r[3])
            a["cid"] = r[0]
        for r in self.store.all("SELECT entry_id,trade_id,qty FROM qty_entries WHERE entry_id>? AND run_id=? ORDER BY entry_id",
                                (a["qid"], self.run_id)):
            a["qty"][r[1]] += D(r[2])
            a["qid"] = r[0]
        for r in self.store.all("SELECT * FROM balances WHERE run_id=?", (self.run_id,)):
            for b in ("settled", "unsettled"):
                j = a["cash"][(r["sleeve_id"], r["asset"], b)]
                if j != D(r[b]):
                    problems.append(f"{r['sleeve_id']} {r['asset']} {b}: journal {j} projection {r[b]}")
        by_symbol: dict[str, Decimal] = defaultdict(lambda: D0)
        for r in self.store.all("SELECT l.trade_id, l.symbol, l.qty, t.direction FROM lots l JOIN trades t USING(trade_id) WHERE l.run_id=?", (self.run_id,)):
            by_symbol[r["symbol"]] += D(r["qty"])
            if D(r["qty"]) * r["direction"] < 0:
                problems.append(f"lot {r['trade_id']}: sold more than it owned, {r['qty']} {r['symbol']}")
            if a["qty"][r["trade_id"]] != D(r["qty"]):
                problems.append(f"lot {r['trade_id']}: journal {a['qty'][r['trade_id']]} projection {r['qty']}")
        if broker_positions is not None:
            for sym in set(by_symbol) | set(broker_positions):
                bot, brk = by_symbol.get(sym, D0), broker_positions.get(sym, D0)
                if bot != brk:
                    problems.append(f"{sym}: attributable lots {ds(bot)} broker {ds(brk)}")
        if record:
            self.store.insert("reconciliations", dict(run_id=self.run_id, scope="ledger", status="MISMATCH" if problems else "OK",
                                                      detail=dumps({"problems": problems, "broker_compared": broker_positions is not None}),
                                                      known_at=iso(ts)))
        return problems


_ = OrderState  # re-exported for callers that only import the ledger

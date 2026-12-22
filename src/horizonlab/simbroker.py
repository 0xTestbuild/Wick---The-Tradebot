"""Simulated venue used by replay, offline and shadow modes.

Rules (docs/ASSUMPTIONS.md): a market order fills at the first bar open at or after submission, plus configured delay.
Fills use the executable side plus slippage. A resting stop fills at the worse of its trigger and the bar open. If one bar
touches both a stop and a target, the stop is assumed to have come first.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable

from .config import CostConfig
from .costs import compute_fee, executable, round_price
from .market import InstrumentData
from .models import BrokerEvent, BrokerReject, Order, OrderReport, OrderRequest, OrderState, VenueRules
from .util import D, D0, floor_step, from_epoch

LATENCY = timedelta(seconds=1)


@dataclass
class _Live:
    req: OrderRequest
    broker_id: str
    skip: int
    left: Decimal
    state: OrderState
    fills: list[BrokerEvent]
    split_fill: bool = False


class SimBroker:
    name = "sim"
    resting_stops = True

    def __init__(self, data: dict[str, InstrumentData], rules: dict[str, VenueRules], costs: CostConfig,
                 asset_usd: Callable[[], dict[str, Decimal]], now: Callable[[], datetime], account: str = "sim"):
        self.data, self._rules, self.costs, self.asset_usd, self.now, self.account = data, rules, costs, asset_usd, now, account
        self.live: dict[str, _Live] = {}
        self.done: dict[str, _Live] = {}
        self.queue: list[BrokerEvent] = []
        self._pos: dict[str, Decimal] = {}
        self._n = 0
        self._entries = 0

    # --- broker interface ---
    def rules(self, symbol: str) -> VenueRules:
        return self._rules[symbol]

    def submit(self, req: OrderRequest) -> BrokerEvent:
        r = self._rules[req.symbol]
        if req.client_order_id in self.live or req.client_order_id in self.done:
            raise BrokerReject("duplicate client order id")
        if floor_step(req.qty, r.qty_step) != req.qty or req.qty < r.min_qty:
            raise BrokerReject(f"quantity {req.qty} violates step {r.qty_step} or minimum {r.min_qty}")
        if r.accounting == "spot" and req.side == "SELL":          # a spot venue sells only what the account holds and has not promised elsewhere
            busy = sum((o.left for o in self.live.values() if o.req.symbol == req.symbol and o.req.side == "SELL" and not (req.oco_group and o.req.oco_group == req.oco_group)), D0)
            if req.qty > self._pos.get(req.symbol, D0) - busy:
                raise BrokerReject("insufficient balance: more than the account holds")
        self._n += 1
        split = False
        if not req.reduce_only and self.costs.partial_fill_every:
            self._entries += 1
            split = self._entries % self.costs.partial_fill_every == 0
        self.live[req.client_order_id] = _Live(req, f"SIM{self._n}", self.costs.delay_bars if req.type == "MARKET" else 0,
                                               req.qty, OrderState.ACKNOWLEDGED, [], split)
        return BrokerEvent("ACK", req.client_order_id, self.now(), f"SIM{self._n}")

    def cancel(self, client_order_id: str) -> None:
        o = self.live.pop(client_order_id, None)
        if o is None:
            return
        o.state = OrderState.CANCELED
        self.done[client_order_id] = o
        self.queue.append(BrokerEvent("CANCELED", client_order_id, self.now(), o.broker_id))

    def poll(self) -> list[BrokerEvent]:
        q, self.queue = self.queue, []
        return q

    def lookup(self, client_order_id: str) -> OrderReport | None:
        o = self.live.get(client_order_id) or self.done.get(client_order_id)
        return OrderReport(client_order_id, o.broker_id, o.state, list(o.fills)) if o else None

    def positions(self) -> dict[str, Decimal]:
        return {k: v for k, v in self._pos.items() if v != 0}

    def open_orders(self) -> list[str]:
        return list(self.live)

    def restore(self, orders: list[Order], positions: dict[str, Decimal]) -> None:
        """Rebuild venue state after a restart of a replay."""
        self._pos = dict(positions)
        for o in orders:
            if o.open:
                self._n += 1
                self.live[o.client_order_id] = _Live(
                    OrderRequest(o.client_order_id, o.symbol, o.side, o.qty, o.type, o.trigger_price, o.price_bound,
                                 o.purpose != "entry", oco_group=o.oco_group), o.broker_order_id or f"SIM{self._n}", 0,
                    o.remaining, OrderState.ACKNOWLEDGED, [])

    # --- simulation ---
    def on_open(self, symbol: str, i: int) -> None:
        """Bar i of symbol starts. Fill waiting market orders at its open."""
        if not self.live:
            return
        q = None
        for cid in [c for c, o in self.live.items() if o.req.symbol == symbol and o.req.type == "MARKET"]:
            o = self.live[cid]
            if o.skip > 0:
                o.skip -= 1
                continue
            r = self._rules[symbol]
            q = q or self.data[symbol].quote_at_open(i, r)
            px = executable(r, q, o.req.side)
            b = o.req.price_bound
            if b is not None and ((o.req.side == "BUY" and px > b) or (o.req.side == "SELL" and px < b)):
                continue                                     # outside the execution bound: stays open until its window closes
            qty = o.left
            if o.split_fill and not o.fills:
                half = floor_step(o.left / 2, r.qty_step)
                qty = half if half >= r.min_qty and half < o.left else o.left
            edge = q.ask if o.req.side == "BUY" else q.bid
            self._fill(o, qty, px, q.mid, abs(edge - q.mid), abs(px - edge), from_epoch(int(self.data[symbol].op[i])) + LATENCY,
                       "market order at bar open")

    def on_range(self, symbol: str, i: int) -> None:
        """Bar i of symbol completed. Trigger resting orders, stops before targets."""
        if not self.live:
            return
        resting = [o for o in self.live.values() if o.req.symbol == symbol and o.req.type in ("STOP", "TAKE_PROFIT")]
        if not resting:
            return
        d, r = self.data[symbol], self._rules[symbol]
        op, hi, lo, t = d.o[i], d.h[i], d.l[i], from_epoch(int(d.cl[i]))
        hs_f = float(r.half_spread_bps) / 10000
        for o in sorted(resting, key=lambda x: x.req.type != "STOP"):
            if o.req.client_order_id not in self.live:
                continue
            trig, sell = o.req.trigger_price, o.req.side == "SELL"
            tf = float(trig)
            if o.req.type == "STOP":
                if (sell and lo <= tf) or (not sell and hi >= tf):
                    mid = min(D(float(op)), trig) if sell else max(D(float(op)), trig)
                    hs = mid * r.half_spread_bps / 10000
                    edge = mid - hs if sell else mid + hs
                    slip = edge * r.slippage_bps / 10000
                    px = round_price(edge - slip if sell else edge + slip, r.price_tick, o.req.side)
                    self._fill(o, o.left, px, mid, hs, abs(px - edge), t, "stop triggered inside the bar")
            elif (sell and hi * (1 - hs_f) >= tf) or (not sell and lo * (1 + hs_f) <= tf):
                px = round_price(trig, r.price_tick, "BUY" if sell else "SELL")
                hs = px * r.half_spread_bps / 10000
                self._fill(o, o.left, px, px + hs if sell else px - hs, hs, D0, t, "target reached inside the bar")

    def _fill(self, o: _Live, qty: Decimal, px: Decimal, mid: Decimal, hs: Decimal, slip: Decimal, ts: datetime, why: str) -> None:
        r = self._rules[o.req.symbol]
        fee = compute_fee(r, o.req.side, qty, px, ts, self.asset_usd(), self.costs.fee_mult if r.fee_schedule != "flat" else D(1))
        ev = BrokerEvent("FILL", o.req.client_order_id, ts, o.broker_id, f"{o.req.client_order_id}/{len(o.fills) + 1}", qty, px,
                         fee.amount, fee.asset, mid, hs, slip, why)
        o.fills.append(ev)
        o.left -= qty
        sign = 1 if o.req.side == "BUY" else -1
        got = qty - (fee.amount if fee.asset == self.data[o.req.symbol].instrument.base and r.accounting == "spot" else 0)
        self._pos[o.req.symbol] = self._pos.get(o.req.symbol, D0) + sign * (got if sign > 0 else qty)
        self.queue.append(ev)
        cid = o.req.client_order_id
        if o.left <= 0:
            o.state = OrderState.FILLED
            self.done[cid] = self.live.pop(cid)
            if o.req.oco_group:
                for c in [c for c, x in self.live.items() if x.req.oco_group == o.req.oco_group]:
                    self.cancel(c)
        else:
            o.state = OrderState.PARTIALLY_FILLED

    def adjust_position(self, symbol: str, ratio: Decimal) -> None:
        self._pos[symbol] = self._pos.get(symbol, D0) * ratio

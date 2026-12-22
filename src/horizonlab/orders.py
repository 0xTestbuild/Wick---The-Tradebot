"""Order lifecycle: durable intent, submit, acknowledge, fill, cancel, unknown, reconcile.

An intent is committed before it is sent. A timeout leaves the order UNKNOWN with its reservation held until the venue
answers. Executions are booked once per execution id, whatever state the order is in.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable, Protocol

from .ledger import FillEffect, Ledger
from .models import (TERMINAL, Broker, BrokerEvent, BrokerReject, BrokerTimeout, Order, OrderRequest, OrderState, Trade,
                     order_from_doc)
from .util import D, digest

NOT_FOUND_CONFIRMATIONS = 2
UNCERTAIN = (OrderState.UNKNOWN, OrderState.SUBMITTED, OrderState.CANCEL_REQUESTED)


class Hooks(Protocol):
    def on_fill(self, order: Order, ev: BrokerEvent, effects: list[FillEffect]) -> None: ...
    def on_done(self, order: Order) -> None: ...
    def incident(self, kind: str, message: str, action: str, resume: str, *, symbol: str | None = None,
                 trade_id: str | None = None, key: str | None = None, status: str = "OPEN") -> None: ...
    def settles_at(self, symbol: str, side: str, ts: datetime) -> datetime | None: ...


class OrderManager:
    def __init__(self, ledger: Ledger, broker: Broker, trades: dict[str, Trade], now: Callable[[], datetime], hooks: Hooks):
        self.ledger, self.store, self.broker, self.trades, self.now, self.hooks = ledger, ledger.store, broker, trades, now, hooks
        self.orders: dict[str, Order] = {}          # open orders only
        self.by_cid: dict[str, str] = {}
        rid = ledger.run_id
        self._n = self.store.one("SELECT COUNT(*) FROM orders WHERE run_id=?", (rid,))[0]
        for r in self.store.all("SELECT doc FROM orders WHERE run_id=?", (rid,)):
            o = order_from_doc(json.loads(r[0]))
            self.by_cid[o.client_order_id] = o.order_id
            if o.open:
                self.orders[o.order_id] = o

    # --- identity ---
    def new_ids(self) -> tuple[str, str]:
        self._n += 1
        return f"{self.ledger.run_id}:O{self._n:05d}", f"hl-{digest([self.ledger.run_id, self._n], 24)}"

    def track(self, o: Order) -> None:
        self.orders[o.order_id] = o
        self.by_cid[o.client_order_id] = o.order_id

    def for_trade(self, trade_id: str, *purposes: str) -> list[Order]:
        return [o for o in self.orders.values() if o.trade_id == trade_id and (not purposes or o.purpose in purposes)]

    def _load(self, order_id: str) -> Order | None:
        if order_id in self.orders:
            return self.orders[order_id]
        r = self.store.one("SELECT doc FROM orders WHERE order_id=?", (order_id,))
        return order_from_doc(json.loads(r[0])) if r else None

    def _set(self, o: Order, state: OrderState, note: str = "", **extra: Any) -> None:
        o.state = state
        self.ledger.save_order(o, self.now(), note, extra)

    # --- outbound ---
    def submit(self, o: Order) -> None:
        """Send a persisted intent. The SUBMITTED state is durable before the request leaves the process."""
        with self.store.tx():
            o.submit_attempts += 1
            self._set(o, OrderState.SUBMITTED, "sending to venue", attempt=o.submit_attempts)
        req = OrderRequest(o.client_order_id, o.symbol, o.side, o.qty, o.type, o.trigger_price, o.price_bound,
                           reduce_only=o.purpose != "entry", oco_group=o.oco_group, expires_at=o.expires_at)
        try:
            ack = self.broker.submit(req)
        except BrokerReject as e:
            with self.store.tx():
                o.reason = str(e)
                self._finish(o, OrderState.REJECTED, f"venue refused: {e}")
            return
        except BrokerTimeout as e:
            with self.store.tx():
                self._set(o, OrderState.UNKNOWN, f"no reply from venue: {e}")
                self.hooks.incident("ORDER_STATUS_UNKNOWN", f"The venue did not answer for order {o.client_order_id}.",
                                    "Funds stay reserved and nothing is resubmitted.", "A successful status lookup at the venue.",
                                    symbol=o.symbol, trade_id=o.trade_id, key=o.order_id)
            return
        self.handle(ack)

    def request_cancel(self, o: Order, why: str) -> None:
        if o.state == OrderState.INTENT:
            self._finish(o, OrderState.CANCELED, why)
            return
        if o.state in (OrderState.CANCEL_REQUESTED,) or o.state in TERMINAL:
            return
        if o.state == OrderState.UNKNOWN:
            return                                    # never cancel blind: reconcile first
        o.reason = why
        self._set(o, OrderState.CANCEL_REQUESTED, why)
        try:
            self.broker.cancel(o.client_order_id)
        except BrokerTimeout as e:
            self.hooks.incident("CANCEL_UNCONFIRMED", f"Cancel of {o.client_order_id} was not confirmed: {e}",
                                "The order is treated as live until the venue confirms.", "A status lookup at the venue.",
                                symbol=o.symbol, trade_id=o.trade_id, key=o.order_id)

    # --- inbound ---
    def drain(self) -> None:
        while evs := self.broker.poll():
            for ev in evs:
                self.handle(ev)

    def handle(self, ev: BrokerEvent) -> None:
        oid = self.by_cid.get(ev.client_order_id)
        if oid is None:
            self.hooks.incident("UNKNOWN_ACTIVITY", f"Venue reported order {ev.client_order_id or ev.broker_order_id} that this run did not create.",
                                "It is ignored and never cancelled or adopted. New entries on this account stop.",
                                "Manual review of the account.", key=ev.client_order_id or ev.broker_order_id)
            return
        o = self._load(oid)
        assert o is not None
        with self.store.tx():
            if ev.broker_order_id:
                o.broker_order_id = ev.broker_order_id
            if ev.kind == "ACK":
                if o.state in (OrderState.SUBMITTED, OrderState.UNKNOWN, OrderState.INTENT):
                    self._set(o, OrderState.ACKNOWLEDGED, "venue accepted the order")
            elif ev.kind == "FILL":
                self._fill(o, ev)
            elif ev.kind == "CORRECTION":
                self._correct(o, ev)
            elif ev.kind in ("CANCELED", "EXPIRED", "REJECTED"):
                if o.state not in TERMINAL:
                    self._finish(o, OrderState(ev.kind), ev.reason or o.reason or ev.kind.lower())

    def _fill(self, o: Order, ev: BrokerEvent) -> None:
        was_terminal = o.state in TERMINAL
        effects = self.ledger.post_fill(o, ev, self.trades, self.broker.rules(o.symbol),
                                        self.hooks.settles_at(o.symbol, o.side, ev.ts))
        if not effects:
            return                                    # duplicate execution, already booked
        if o.remaining <= 0:
            self._set(o, OrderState.FILLED, "filled", exec_id=ev.exec_id)
            self.ledger.release(o, self.now(), "order filled")
            self.orders.pop(o.order_id, None)
        else:
            keep = o.state if (o.state == OrderState.CANCEL_REQUESTED or was_terminal) else OrderState.PARTIALLY_FILLED
            self._set(o, keep, "partial fill", exec_id=ev.exec_id)
            if not was_terminal:
                self.ledger.release(o, self.now(), "partial fill", fraction_left=o.remaining / o.qty)
        if was_terminal:
            self.hooks.incident("LATE_FILL", f"A fill arrived for {o.client_order_id} after it was closed locally.",
                                "The fill is booked because it is economically real.", "No action needed once reconciled.",
                                symbol=o.symbol, trade_id=o.trade_id, key=o.order_id)
        self.hooks.on_fill(o, ev, effects)
        if o.state == OrderState.FILLED:
            self.hooks.on_done(o)

    def _correct(self, o: Order, ev: BrokerEvent) -> None:
        """ev.exec_id names the execution, ev.reason the venue's correction id. Quantity changes and busts go to a person."""
        booked = self.store.one("SELECT qty FROM fills WHERE run_id=? AND exec_key=?", (self.ledger.run_id, ev.exec_id))
        if booked is not None and ev.qty == D(booked[0]):
            self.ledger.correct_price(ev.exec_id, ev.price, ev.ts, o, self.trades, self.broker.rules(o.symbol), ev.reason or f"{ev.exec_id}@{ev.price}")
            return
        self.hooks.incident("FILL_CORRECTION_REVIEW", f"The venue changed or cancelled execution {ev.exec_id} of {o.client_order_id}.",
                            "Nothing is booked automatically and new entries stop.", "Manual review of the account.", symbol=o.symbol, trade_id=o.trade_id, key=ev.exec_id)

    def _finish(self, o: Order, state: OrderState, note: str) -> None:
        with self.store.tx():
            self._set(o, state, note)
            self.ledger.release(o, self.now(), note)
            self.orders.pop(o.order_id, None)
            self.hooks.on_done(o)

    # --- reconciliation ---
    def uncertain(self) -> bool:
        return any(o.state in UNCERTAIN for o in self.orders.values())

    def recover(self) -> None:
        """After a restart: close intents that never left the process, then ask the venue about every other open order."""
        for o in list(self.orders.values()):
            if o.state == OrderState.INTENT:          # SUBMITTED is committed before sending, so INTENT was never sent
                self._finish(o, OrderState.CANCELED, "the process stopped before this order was sent")
        self.reconcile(every_open_order=True)

    def reconcile(self, every_open_order: bool = False) -> None:
        """Ask the venue about uncertain orders. Funds stay reserved until the answer is definitive."""
        for o in list(self.orders.values()):
            if not (o.state in UNCERTAIN or every_open_order):
                continue
            if o.state == OrderState.INTENT:          # crashed after commit, before sending: provably never sent
                continue
            try:
                rep = self.broker.lookup(o.client_order_id)
            except BrokerTimeout:
                continue
            if rep is None:
                with self.store.tx():
                    o.not_found_checks += 1
                    self._set(o, OrderState.UNKNOWN, f"venue has no record (check {o.not_found_checks} of {NOT_FOUND_CONFIRMATIONS})")
                if o.not_found_checks >= NOT_FOUND_CONFIRMATIONS:
                    self._not_received(o)
                continue
            for ev in rep.fills:
                self.handle(ev)
            o = self.orders.get(o.order_id)
            if o is None:
                continue
            with self.store.tx():
                o.broker_order_id = rep.broker_order_id or o.broker_order_id
                if rep.state in TERMINAL and rep.state != OrderState.FILLED:
                    self._finish(o, rep.state, "state confirmed by venue")
                elif rep.state != o.state and not (o.state == OrderState.CANCEL_REQUESTED):
                    self._set(o, rep.state, "state confirmed by venue")
                self.hooks.incident("ORDER_STATUS_UNKNOWN", "Venue confirmed the order status.", "", "", symbol=o.symbol,
                                    trade_id=o.trade_id, key=o.order_id, status="RESOLVED")

    def _not_received(self, o: Order) -> None:
        self.hooks.incident("ORDER_STATUS_UNKNOWN", "Venue confirmed it never received the order.", "", "", symbol=o.symbol,
                            trade_id=o.trade_id, key=o.order_id, status="RESOLVED")
        if o.expires_at and self.now() <= o.expires_at or o.purpose != "entry":
            o.not_found_checks = 0
            self.submit(o)                            # same client id, so the venue can still reject a duplicate
        else:
            self._finish(o, OrderState.EXPIRED, "never reached the venue and its entry window has closed")

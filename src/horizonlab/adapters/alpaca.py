"""Alpaca paper trading through alpaca-py. Fractional shares, day orders, regular session only.

Entries are day limit orders at the engine's conservative bound, exits are day market orders. Executions are read from
account activities, because each one has its own identifier there. The paper environment charges no regulatory fees and
pays no dividends, so paper results are slightly better than a real account; reports say so.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import requests
from alpaca.common.exceptions import APIError
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.trading.client import TradingClient

from ..costs import offline_rules
from ..models import BrokerEvent, BrokerReject, BrokerTimeout, OrderReport, OrderRequest, OrderState, Quote, VenueRules
from ..util import D, D0, ds, epoch, iso
from .common import (LIVE_HOSTS, PAPER_HOSTS, AccountInfo, Bar, CashActivity, CredentialMismatch, Eligibility, Redactor, Venue, complete, guard, parse_ts, quote_cost_fields,
                     read)

STATE = {"new": OrderState.ACKNOWLEDGED, "accepted": OrderState.ACKNOWLEDGED, "pending_new": OrderState.ACKNOWLEDGED, "accepted_for_bidding": OrderState.ACKNOWLEDGED,
         "held": OrderState.ACKNOWLEDGED, "stopped": OrderState.ACKNOWLEDGED, "calculated": OrderState.ACKNOWLEDGED, "suspended": OrderState.ACKNOWLEDGED,
         "pending_review": OrderState.ACKNOWLEDGED, "pending_replace": OrderState.ACKNOWLEDGED, "partially_filled": OrderState.PARTIALLY_FILLED, "filled": OrderState.FILLED,
         "pending_cancel": OrderState.CANCEL_REQUESTED, "canceled": OrderState.CANCELED, "expired": OrderState.EXPIRED, "done_for_day": OrderState.EXPIRED,
         "replaced": OrderState.REPLACED, "rejected": OrderState.REJECTED}


class Alpaca(Venue):
    name = "alpaca"

    def __init__(self, key: str, secret: str, *, mode: str = "paper", feed: str = "iex", transport: Any = None):
        super().__init__(mode, Redactor(key, secret))
        if mode == "paper" and key.startswith("AK"):
            raise CredentialMismatch("this looks like a live Alpaca key (AK...); paper mode needs a paper key (PK...)")
        if mode == "live" and key.startswith("PK"):
            raise CredentialMismatch("this looks like a paper Alpaca key (PK...); live mode needs a live key")
        hosts = PAPER_HOSTS["alpaca"] if mode == "paper" else LIVE_HOSTS["alpaca"]
        self.api = TradingClient(key, secret, paper=mode == "paper", raw_data=True)
        self.data = StockHistoricalDataClient(key, secret, raw_data=True)
        for c in (self.api, self.data):
            guard(c._session, hosts, transport)
            c._retry = 0                          # the library would resend orders after a gateway timeout; the engine decides instead
        self.endpoint, self.feed = str(getattr(self.api._base_url, "value", self.api._base_url)), feed

    # --- transport ---
    def _call(self, client: Any, method: str, path: str, data: dict | None = None, **kw: Any) -> Any:
        try:
            return client._request(method, path, data, **kw)
        except APIError as e:
            code, text = e.status_code or 0, self.redact(e)
            if code in (408, 429) or code >= 500 or code == 0:
                raise BrokerTimeout(f"HTTP {code}: {text[:200]}") from None
            err = BrokerReject(f"HTTP {code}: {text[:200]}")
            err.status = code
            raise err from None
        except requests.RequestException as e:
            raise BrokerTimeout(self.redact(e)[:200]) from None

    def _get(self, path: str, data: dict | None = None) -> Any:
        return read(lambda: self._call(self.api, "GET", path, data))

    # --- account and instruments ---
    def account_info(self) -> AccountInfo:
        a = self._get("/account")
        self.account = a["account_number"]
        ok = a.get("status") == "ACTIVE" and not a.get("trading_blocked") and not a.get("account_blocked") and not a.get("trade_suspended_by_user")
        return AccountInfo(self.account, a["currency"], D(a["cash"]), D(a["buying_power"]), ok, {"status": a.get("status"), "multiplier": a.get("multiplier")})

    def eligibility(self, symbols: list[str]) -> list[Eligibility]:
        out = []
        for s in symbols:
            try:
                a = self._get(f"/assets/{s}")
            except BrokerReject as e:
                out.append(Eligibility(s, False, str(e)))
                continue
            why = next((w for ok, w in ((a.get("status") == "active", "not active"), (a.get("tradable"), "not tradable"), (a.get("fractionable"), "not fractionable, a $10 order cannot be placed")) if not ok), "")
            base = offline_rules(s)
            self._rules[s] = VenueRules(s, "alpaca", iso(datetime.now(UTC)), "asset record of the account, fee and slippage assumptions from docs/ASSUMPTIONS.md", True, base.price_tick,
                                        Decimal("0.000000001"), Decimal("0.000000001"), Decimal(1), "spot", 1, fee_schedule="us_equity_regulatory", slippage_bps=base.slippage_bps,
                                        fractionable=bool(a.get("fractionable")), notes="Paper accounts are not charged regulatory fees; estimates still include them.")
            out.append(Eligibility(s, not why, why))
        return out

    # --- orders ---
    def submit(self, req: OrderRequest) -> BrokerEvent:
        body: dict[str, Any] = {"symbol": req.symbol, "qty": ds(req.qty), "side": req.side.lower(), "time_in_force": "day", "client_order_id": req.client_order_id, "extended_hours": False}
        body |= {"type": "limit", "limit_price": ds(req.price_bound)} if req.price_bound is not None else {"type": "market"}
        self._sent[req.client_order_id] = self.last_quote.get(req.symbol)
        try:
            r = self._call(self.api, "POST", "/orders", body)
        except BrokerReject as e:
            if getattr(e, "status", 0) == 422 and "client_order_id" in str(e) and (rep := self.lookup(req.client_order_id)):
                return BrokerEvent("ACK", req.client_order_id, datetime.now(UTC), rep.broker_order_id, reason="already at the venue")
            raise
        self.saw(r["status"])
        return BrokerEvent("ACK", req.client_order_id, parse_ts(r["submitted_at"] or r["created_at"]), r["id"])

    def _order(self, cid: str) -> dict | None:
        try:
            return self._get("/orders:by_client_order_id", {"client_order_id": cid})
        except BrokerReject as e:
            if getattr(e, "status", 0) == 404:
                return None
            raise BrokerTimeout(str(e)) from None        # an auth or request problem proves nothing about the order

    def cancel(self, client_order_id: str) -> None:
        o = self._order(client_order_id)
        if o is None or STATE.get(o["status"]) in (OrderState.FILLED, OrderState.CANCELED, OrderState.EXPIRED, OrderState.REJECTED):
            return
        try:
            self._call(self.api, "DELETE", f"/orders/{o['id']}")
        except BrokerReject:
            return                                        # no longer cancelable: the next lookup shows the truth

    def _activities(self, kind: str, after: datetime) -> list[dict]:
        out, token = [], None
        while True:
            q = {"after": iso(after), "direction": "asc", "page_size": 100} | ({"page_token": token} if token else {})
            page = self._get(f"/account/activities/{kind}", q) or []
            out += page
            if len(page) < 100:
                return out
            token = page[-1]["id"]

    def _fill(self, a: dict, cid: str) -> BrokerEvent:
        side, px = a["side"].upper().replace("SELL_SHORT", "SELL"), D(a["price"])
        return BrokerEvent("FILL", cid, parse_ts(a["transaction_time"]), a["order_id"], a["id"], D(a["qty"]), px, D0, "USD", reason="paper account charges no regulatory fees",
                           **quote_cost_fields(self._sent.get(cid), px, side))

    def lookup(self, client_order_id: str) -> OrderReport | None:
        o = self._order(client_order_id)
        if o is None:
            return None
        self.saw(o["status"])
        filled = D(o.get("filled_qty") or 0)
        t0 = parse_ts(o.get("submitted_at") or o["created_at"]) - timedelta(minutes=1)
        fills = [self._fill(a, client_order_id) for a in self._activities("FILL", t0) if a["order_id"] == o["id"]] if filled > 0 else []
        return complete(OrderReport(client_order_id, o["id"], STATE.get(o["status"], OrderState.UNKNOWN), fills), filled)

    def recent_fills(self, since: datetime) -> list[BrokerEvent]:
        ids: dict[str, str] = {}
        out = []
        for a in self._activities("FILL", since):
            if a["order_id"] not in ids:
                ids[a["order_id"]] = self._get(f"/orders/{a['order_id']}")["client_order_id"]
            out.append(self._fill(a, ids[a["order_id"]]))
        return out

    def open_orders(self) -> list[str]:
        return [o["client_order_id"] for o in self._get("/orders", {"status": "open", "limit": 500})]

    def positions(self) -> dict[str, Decimal]:
        return {p["symbol"]: D(p["qty"]) * (-1 if p["side"] == "short" and D(p["qty"]) > 0 else 1) for p in self._get("/positions")}

    def cash_activities(self, since: datetime) -> list[CashActivity]:
        return [CashActivity(a["id"], "dividend", a["symbol"], D(a["net_amount"]), datetime.strptime(a["date"], "%Y-%m-%d").replace(tzinfo=UTC), {"per_share": a.get("per_share_amount")})
                for a in self._activities("DIV", since) if a.get("symbol")]

    # --- market data ---
    def _data(self, path: str, q: dict, **kw: Any) -> Any:
        return read(lambda: self._call(self.data, "GET", path, q, **kw))

    def quote(self, symbol: str) -> Quote:
        q = self._data(f"/stocks/{symbol}/quotes/latest", {"feed": self.feed})["quote"]
        b, a = D(q["bp"]), D(q["ap"])
        if b <= 0 or a <= 0 or a < b:
            raise BrokerTimeout("the venue returned no two sided quote")
        x = Quote(symbol, parse_ts(q["t"]), b, a, (a + b) / 2, f"alpaca {self.feed} quote", simulated_spread=False)
        self.last_quote[symbol] = x
        return x

    def bars(self, symbol: str, start: datetime, end: datetime, feed: str | None = None) -> list[Bar]:
        out, token = [], None
        while True:
            q = {"timeframe": "30Min", "start": iso(start), "end": iso(end), "adjustment": "raw", "feed": feed or self.feed, "limit": 10000} | ({"page_token": token} if token else {})
            r = self._data(f"/stocks/{symbol}/bars", q)
            for b in r.get("bars") or []:
                t = epoch(parse_ts(b["t"]))
                out.append(Bar(t, t + 1800, str(b["o"]), str(b["h"]), str(b["l"]), str(b["c"]), str(b["v"])))
            token = r.get("next_page_token")
            if not token:
                return out

    def corporate_actions(self, symbol: str, start: datetime, end: datetime) -> list[dict[str, str]]:
        out, token = [], None
        while True:
            q = {"symbols": symbol, "types": "cash_dividend,forward_split,reverse_split", "start": start.date().isoformat(), "end": end.date().isoformat(), "limit": 1000}
            r = self._data("/corporate-actions", q | ({"page_token": token} if token else {}), api_version="v1")
            c = r.get("corporate_actions", {})
            out += [{"kind": "dividend", "ex_date": x["ex_date"], "amount": str(x["rate"]), "pay_date": x.get("payable_date"), "source": "alpaca corporate actions"} for x in c.get("cash_dividends", [])]
            for k in ("forward_splits", "reverse_splits"):
                out += [{"kind": "split", "ex_date": x["ex_date"], "amount": str(D(x["new_rate"]) / D(x["old_rate"])), "pay_date": None, "source": "alpaca corporate actions"} for x in c.get(k, [])]
            token = r.get("next_page_token")
            if not token:
                return sorted(out, key=lambda x: x["ex_date"])

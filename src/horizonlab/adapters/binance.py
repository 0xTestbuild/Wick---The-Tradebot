"""Binance Spot Testnet through ccxt. Raw endpoints are used so that prices and quantities stay exact strings.

Entries are limit orders at the engine's conservative bound, exits are market orders. Test funds have no value and the test
venue is reset about once a month, which removes orders and balances; the runner then stops for review.
Signals use public production candles, because the test venue keeps little history. Orders, fills and marks use the test
order book. The runner refuses entries when the two prices differ too much.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import ccxt

from ..config import INSTRUMENTS
from ..costs import offline_rules
from ..models import BrokerEvent, BrokerReject, BrokerTimeout, OrderReport, OrderRequest, OrderState, Quote, VenueRules
from ..util import D, D0, ds, epoch, from_epoch, iso
from .common import (LIVE_HOSTS, PAPER_HOSTS, PUBLIC_DATA_HOSTS, AccountInfo, Bar, CashActivity, Eligibility, EndpointRefused, Redactor, Venue, complete, guard, quote_cost_fields, read)

STATE = {"NEW": OrderState.ACKNOWLEDGED, "PENDING_NEW": OrderState.ACKNOWLEDGED, "PARTIALLY_FILLED": OrderState.PARTIALLY_FILLED, "FILLED": OrderState.FILLED, "CANCELED": OrderState.CANCELED,
         "PENDING_CANCEL": OrderState.CANCEL_REQUESTED, "REJECTED": OrderState.REJECTED, "EXPIRED": OrderState.EXPIRED, "EXPIRED_IN_MATCH": OrderState.EXPIRED}


def native(symbol: str) -> str:
    return symbol.replace("/", "")


class Binance(Venue):
    name = "binance"

    def __init__(self, key: str, secret: str, *, mode: str = "paper", transport: Any = None):
        super().__init__(mode, Redactor(key, secret))
        opt = {"timeout": 15000, "enableRateLimit": transport is None, "requests_trust_env": True, "options": {"defaultType": "spot", "warnOnFetchOpenOrdersWithoutSymbol": False}}
        self.api = ccxt.binance(opt | {"apiKey": key, "secret": secret})
        if mode == "paper":
            self.api.set_sandbox_mode(True)
        guard(self.api.session, PAPER_HOSTS["binance"] if mode == "paper" else LIVE_HOSTS["binance"], transport)
        self.endpoint = self.api.urls["api"]["private"]
        self.public = ccxt.binance(opt)                # keyless: production market data only
        self.public.urls["api"]["public"] = "https://data-api.binance.vision/api/v3"
        guard(self.public.session, PUBLIC_DATA_HOSTS["binance"], transport)

    def _call(self, fn: Any, params: dict | None = None) -> Any:
        try:
            return fn(params or {})
        except ccxt.OrderNotFound:
            raise
        except (ccxt.NetworkError, ccxt.BadResponse, ccxt.OperationFailed) as e:
            raise BrokerTimeout(self.redact(e)[:200]) from None
        except ccxt.BaseError as e:
            raise BrokerReject(self.redact(e)[:200]) from None

    def _get(self, fn: Any, params: dict | None = None) -> Any:
        return read(lambda: self._call(fn, params))

    # --- account and instruments ---
    def account_info(self) -> AccountInfo:
        self._call(lambda _p: self.api.load_time_difference())
        a = self._get(self.api.privateGetAccount, {"omitZeroBalances": "true"})
        bal = {b["asset"]: D(b["free"]) for b in a["balances"]}
        self.account = str(a.get("uid") or "testnet")
        return AccountInfo(self.account, "USDT", bal.get("USDT", D0), bal.get("USDT", D0), bool(a.get("canTrade")), {"account_type": a.get("accountType"), "permissions": a.get("permissions")})

    def eligibility(self, symbols: list[str]) -> list[Eligibility]:
        import json
        out = []
        info = {s["symbol"]: s for s in self._get(self.api.publicGetExchangeInfo, {"symbols": json.dumps([native(s) for s in symbols], separators=(",", ":"))})["symbols"]}
        for s in symbols:
            x = info.get(native(s))
            if x is None:
                out.append(Eligibility(s, False, "not listed on this venue"))
                continue
            f = {y["filterType"]: y for y in x["filters"]}
            lot, mkt, notional = f["LOT_SIZE"], f.get("MARKET_LOT_SIZE", {}), f.get("NOTIONAL") or f.get("MIN_NOTIONAL") or {}
            step = max(D(lot["stepSize"]), D(mkt.get("stepSize") or 0))
            fee, asset, src = self._fees(s)
            base = offline_rules(s)
            self._rules[s] = VenueRules(s, "binance", iso(datetime.now(UTC)), f"exchangeInfo filters and {src}", True, D(f["PRICE_FILTER"]["tickSize"]), step,
                                        max(D(lot["minQty"]), D(mkt.get("minQty") or 0)), D(notional.get("minNotional") or 0), "spot", 0, fee_rate=fee, fee_asset=asset,
                                        slippage_bps=base.slippage_bps, notes="Binance Spot Testnet, funds without value" if self.mode == "paper" else "")
            types = set(x.get("orderTypes", []))
            why = "" if x["status"] == "TRADING" and x.get("isSpotTradingAllowed") else f"status {x['status']}"
            out.append(Eligibility(s, not why and {"LIMIT", "MARKET"} <= types, why or ("" if {"LIMIT", "MARKET"} <= types else "limit or market orders not offered")))
        return out

    def _fees(self, symbol: str) -> tuple[Decimal, str, str]:
        try:
            c = self._get(self.api.privateGetAccountCommission, {"symbol": native(symbol)})
        except (BrokerReject, BrokerTimeout, AttributeError):
            r = offline_rules(symbol)
            return r.fee_rate, r.fee_asset, "assumed fee (the commission endpoint gave no answer)"
        std, tax, d = c["standardCommission"], c.get("taxCommission", {}), c.get("discount", {})
        rate = max(D(std["taker"]), D(std["maker"])) + max(D(tax.get("taker", 0)), D(tax.get("maker", 0)))
        bnb = str(d.get("enabledForAccount")).lower() == "true" and str(d.get("enabledForSymbol")).lower() == "true"
        return rate * (D(d.get("discount", 1)) if bnb else 1), (d.get("discountAsset") or "BNB") if bnb else "received", "account commission endpoint"

    # --- orders ---
    def submit(self, req: OrderRequest) -> BrokerEvent:
        p = {"symbol": native(req.symbol), "side": req.side, "quantity": ds(req.qty), "newClientOrderId": req.client_order_id, "newOrderRespType": "RESULT"}
        p |= {"type": "LIMIT", "timeInForce": "GTC", "price": ds(req.price_bound)} if req.price_bound is not None else {"type": "MARKET"}
        self._sent[req.client_order_id] = self.last_quote.get(req.symbol)
        try:
            r = self._call(self.api.privatePostOrder, p)
        except BrokerReject as e:
            if "uplicate" in str(e) and (rep := self.lookup_for(req.client_order_id, req.symbol)):
                return BrokerEvent("ACK", req.client_order_id, datetime.now(UTC), rep.broker_order_id, reason="already at the venue")
            raise
        self._symbol[req.client_order_id] = req.symbol
        self.saw(r["status"])
        return BrokerEvent("ACK", req.client_order_id, from_epoch(int(r["transactTime"]) // 1000), str(r["orderId"]))

    @property
    def _symbol(self) -> dict[str, str]:
        return self.__dict__.setdefault("_sym", {})

    def watch(self, client_order_id: str, symbol: str) -> None:
        """This venue finds orders only together with their market, so the runner names it after a restart."""
        self._symbol[client_order_id] = symbol

    def cancel(self, client_order_id: str) -> None:
        try:
            self._call(self.api.privateDeleteOrder, {"symbol": native(self._symbol[client_order_id]), "origClientOrderId": client_order_id})
        except (ccxt.OrderNotFound, BrokerReject):
            return

    def lookup(self, client_order_id: str) -> OrderReport | None:
        if client_order_id not in self._symbol:
            raise BrokerTimeout("market of this order is unknown")
        return self.lookup_for(client_order_id, self._symbol[client_order_id])

    def lookup_for(self, cid: str, symbol: str) -> OrderReport | None:
        try:
            o = self._get(self.api.privateGetOrder, {"symbol": native(symbol), "origClientOrderId": cid})
        except ccxt.OrderNotFound:
            return None
        except BrokerReject as e:
            raise BrokerTimeout(str(e)) from None        # an auth or request problem proves nothing about the order
        self._symbol[cid] = symbol
        self.saw(o["status"])
        filled = D(o["executedQty"])
        fills = [self._fill(t, cid, symbol) for t in self._get(self.api.privateGetMyTrades, {"symbol": native(symbol), "orderId": o["orderId"]})] if filled > 0 else []
        return complete(OrderReport(cid, str(o["orderId"]), STATE.get(o["status"], OrderState.UNKNOWN), fills), filled)

    def _fill(self, t: dict, cid: str, symbol: str) -> BrokerEvent:
        px, side = D(t["price"]), "BUY" if str(t["isBuyer"]).lower() == "true" else "SELL"
        return BrokerEvent("FILL", cid, from_epoch(int(t["time"]) // 1000), str(t["orderId"]), f"{t['symbol']}:{t['id']}", D(t["qty"]), px, D(t["commission"]), t["commissionAsset"],
                           **quote_cost_fields(self._sent.get(cid), px, side))

    def recent_fills(self, since: datetime) -> list[BrokerEvent]:
        out, ids = [], {}
        for s in self._rules:
            for t in self._get(self.api.privateGetMyTrades, {"symbol": native(s), "startTime": epoch(since) * 1000, "limit": 1000}):
                if t["orderId"] not in ids:
                    ids[t["orderId"]] = self._get(self.api.privateGetOrder, {"symbol": native(s), "orderId": t["orderId"]})["clientOrderId"]
                out.append(self._fill(t, ids[t["orderId"]], s))
        return out

    def open_orders(self) -> list[str]:
        return [o["clientOrderId"] for s in self._rules for o in self._get(self.api.privateGetOpenOrders, {"symbol": native(s)})]

    def positions(self) -> dict[str, Decimal]:
        bal = {b["asset"]: D(b["free"]) + D(b["locked"]) for b in self._get(self.api.privateGetAccount, {"omitZeroBalances": "true"})["balances"]}
        return {s: bal.get(INSTRUMENTS[s].base, D0) for s in self._rules}

    def cash_activities(self, since: datetime) -> list[CashActivity]:
        return []                                        # spot positions have no financing

    # --- market data ---
    def quote(self, symbol: str) -> Quote:
        q = self._get(self.api.publicGetTickerBookTicker, {"symbol": native(symbol)})
        now = datetime.now(UTC).replace(microsecond=0)   # this endpoint has no timestamp: the time of receipt is used
        b, a = D(q["bidPrice"]), D(q["askPrice"])
        if b <= 0 or a <= 0:
            raise BrokerTimeout("the venue returned no two sided quote")
        x = Quote(symbol, now, b, a, (a + b) / 2, "binance spot testnet book" if self.mode == "paper" else "binance book", simulated_spread=False)
        self.last_quote[symbol] = x
        return x

    def bars(self, symbol: str, start: datetime, end: datetime) -> list[Bar]:
        out, t = [], epoch(start) * 1000
        while t < epoch(end) * 1000:
            k = self._get(self.public.publicGetKlines, {"symbol": native(symbol), "interval": "30m", "startTime": t, "endTime": epoch(end) * 1000 - 1, "limit": 1000})
            out += [Bar(int(x[0]) // 1000, int(x[0]) // 1000 + 1800, x[1], x[2], x[3], x[4], x[5]) for x in k if int(x[6]) < epoch(end) * 1000]
            if len(k) < 1000:
                break
            t = int(k[-1][0]) + 1
        return out


_ = EndpointRefused

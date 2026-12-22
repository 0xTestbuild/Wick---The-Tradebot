"""A mock exchange that speaks the HTTP dialects of Alpaca, Binance and OANDA. It tests our code, never a real venue."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

import requests

from horizonlab.calendars import get_calendar
from horizonlab.config import INSTRUMENTS
from horizonlab.util import D, D0, ds, epoch, from_epoch, iso, parse_iso


class SteppingClock:
    """Moves only when somebody sleeps."""

    def __init__(self, start: datetime):
        self.t = start

    def now(self) -> datetime:
        return self.t

    def set(self, ts: datetime) -> None:
        return None

    def sleep(self, s: float) -> None:
        self.t += timedelta(seconds=s)


@dataclass
class FakeOrder:
    id: str
    cid: str
    symbol: str
    side: str
    qty: Decimal
    limit: Decimal | None
    at: datetime
    state: str = "OPEN"                 # OPEN, FILLED, CANCELED
    why: str = ""
    fills: list[dict] = field(default_factory=list)

    @property
    def filled(self) -> Decimal:
        return sum((f["qty"] for f in self.fills), D0)


class FakeExchange:
    def __init__(self, clock: SteppingClock, price, half_spread: str = "0.0001"):
        self.clock, self.price, self.hs = clock, price if callable(price) else (lambda s, t: D(price)), D(half_spread)
        self.orders: dict[str, FakeOrder] = {}
        self.pos: dict[str, Decimal] = {}
        self.n, self.mode, self.requests, self.tx = 100, "fill", [], []
        self.lose_reply_on_post = 0       # the venue accepts the order, the reply never arrives
        self.down = 0                     # number of requests that fail with a gateway error
        self.fee_rate = D0
        self.drop_bars: set[int] = set()
        self.cash_events: list[dict] = []
        self.extended_hours: list[int] = []          # Alpaca also returns bars before and after the regular session
        self.corporate: dict[str, list[dict]] = {}

    def next(self) -> str:
        self.n += 1
        return str(self.n)

    def quote(self, s: str) -> tuple[Decimal, Decimal]:
        m = D(self.price(s, self.clock.now()))
        tick = {"SPY": D("0.01"), "USD_JPY": D("0.001"), "EUR_USD": D("0.00001"), "GBP_USD": D("0.00001")}.get(s, D("0.01"))
        return (m * (1 - self.hs)).quantize(tick), (m * (1 + self.hs)).quantize(tick)

    def place(self, cid: str, symbol: str, side: str, qty: Decimal, limit: Decimal | None) -> FakeOrder:
        o = FakeOrder(self.next(), cid, symbol, side, qty, limit, self.clock.now())
        self.orders[cid] = o
        self.tx.append(("create", o, self.clock.now(), o.id))
        self.match(o)
        return o

    def match(self, o: FakeOrder) -> None:
        b, a = self.quote(o.symbol)
        px = a if o.side == "BUY" else b
        if o.state != "OPEN" or self.mode == "rest" or (o.limit is not None and ((px > o.limit) if o.side == "BUY" else (px < o.limit))):
            return
        q = o.qty - o.filled
        if self.mode == "partial" and not o.fills:
            q = (o.qty / 2).quantize(D("0.00001"))
        f = {"id": self.next(), "qty": q, "price": px, "at": self.clock.now()}
        o.fills.append(f)
        self.tx.append(("fill", o, f["at"], f))
        self.pos[o.symbol] = self.pos.get(o.symbol, D0) + (q if o.side == "BUY" else -q)
        if o.filled == o.qty:
            o.state = "FILLED"

    def cancel(self, o: FakeOrder, why: str = "CLIENT_REQUEST") -> None:
        if o.state == "OPEN":
            o.state, o.why = "CANCELED", why
            self.tx.append(("cancel", o, self.clock.now(), self.next()))

    def bars(self, s: str, a: int, b: int) -> list[tuple[int, Decimal]]:
        cal, out, t = get_calendar(INSTRUMENTS[s].calendar), [], a - a % 1800
        while t < b:
            if t >= a and cal.is_open(from_epoch(t)) and t + 1800 <= epoch(self.clock.now()) and t not in self.drop_bars:
                out.append((t, D(self.price(s, from_epoch(t)))))
            t += 1800
        return out

    # --- transport used below the real client libraries ---
    def send(self, request, **kw):
        u = urlsplit(request.url)
        body = request.body.decode() if isinstance(request.body, bytes) else request.body or ""
        q = dict(parse_qsl(u.query)) | (dict(parse_qsl(body)) if body and not body.startswith("{") else {})
        self.requests.append((request.method, u.hostname, u.path, dict(request.headers), q))
        if self.down:
            self.down -= 1
            return reply(request, 503, {"message": "unavailable"})
        fn = self.alpaca if "alpaca" in u.hostname else self.binance if "binance" in u.hostname else self.oanda
        code, out = fn(request.method, u.path, q, json.loads(body) if body.startswith("{") else {})
        placed = request.method == "POST" and code < 300
        if placed and self.lose_reply_on_post:
            self.lose_reply_on_post -= 1
            raise requests.ConnectionError("connection reset by peer")
        return reply(request, code, out)

    # --- Alpaca ---
    def _al(self, o: FakeOrder) -> dict:
        st = {"OPEN": "partially_filled" if o.fills else "new", "FILLED": "filled", "CANCELED": "canceled"}[o.state]
        return {"id": o.id, "client_order_id": o.cid, "status": st, "submitted_at": iso(o.at), "created_at": iso(o.at), "filled_qty": ds(o.filled), "symbol": o.symbol}

    def alpaca(self, m: str, p: str, q: dict, body: dict):
        by_id = {o.id: o for o in self.orders.values()}
        if p == "/v2/account":
            return 200, {"account_number": "PA000TEST", "currency": "USD", "cash": "100000", "buying_power": "200000", "status": "ACTIVE", "trading_blocked": False, "account_blocked": False, "multiplier": "2"}
        if p.startswith("/v2/assets/"):
            return 200, {"status": "active", "tradable": True, "fractionable": True}
        if p == "/v2/orders" and m == "POST":
            if body["client_order_id"] in self.orders:
                return 422, {"code": 40010001, "message": "client_order_id must be unique"}
            o = self.place(body["client_order_id"], body["symbol"], body["side"].upper(), D(body["qty"]), D(body["limit_price"]) if "limit_price" in body else None)
            return 200, self._al(o) | {"status": "pending_new"}
        if p == "/v2/orders":
            return 200, [self._al(o) for o in self.orders.values() if o.state == "OPEN"]
        if p == "/v2/orders:by_client_order_id":
            return (200, self._al(self.orders[q["client_order_id"]])) if q["client_order_id"] in self.orders else (404, {"code": 40410000, "message": "order not found"})
        if p.startswith("/v2/orders/"):
            o = by_id[p.rsplit("/", 1)[1]]
            if m == "DELETE":
                self.cancel(o)
                return 204, None
            return 200, self._al(o)
        if p == "/v2/account/activities/FILL":
            return 200, [{"id": f"{f['at']:%Y%m%d%H%M%S}::{f['id']}", "order_id": o.id, "side": o.side.lower(), "price": ds(f["price"]), "qty": ds(f["qty"]), "transaction_time": iso(f["at"]), "symbol": o.symbol}
                         for o in self.orders.values() for f in o.fills if f["at"] > parse_iso(q["after"])]
        if p == "/v2/account/activities/DIV":
            return 200, self.cash_events
        if p == "/v2/positions":
            return 200, [{"symbol": s, "qty": ds(abs(v)), "side": "long" if v > 0 else "short"} for s, v in self.pos.items() if v]
        if p.endswith("/quotes/latest"):
            b, a = self.quote("SPY")
            return 200, {"quote": {"t": iso(self.clock.now()).replace("Z", ".123456789Z"), "bp": float(b), "ap": float(a)}}
        if p.endswith("/bars"):
            a, b = epoch(parse_iso(q["start"])), epoch(parse_iso(q["end"]))
            rows = sorted(self.bars("SPY", a, b) + [(t, D(1)) for t in self.extended_hours if a <= t < b])
            return 200, {"bars": [{"t": iso(from_epoch(t)), "o": float(x), "h": float(x), "l": float(x), "c": float(x), "v": 10} for t, x in rows], "next_page_token": None}
        if p == "/v1/corporate-actions":
            return 200, {"corporate_actions": self.corporate, "next_page_token": None}
        raise AssertionError(f"unexpected Alpaca request {m} {p}")

    # --- Binance ---
    def _bn(self, o: FakeOrder) -> dict:
        return {"symbol": o.symbol.replace("/", ""), "orderId": int(o.id), "clientOrderId": o.cid, "transactTime": epoch(o.at) * 1000, "executedQty": ds(o.filled),
                "status": {"OPEN": "PARTIALLY_FILLED" if o.fills else "NEW"}.get(o.state, o.state)}

    def binance(self, m: str, p: str, q: dict, body: dict):
        by_id, sym = {o.id: o for o in self.orders.values()}, next((s for s in INSTRUMENTS if s.replace("/", "") == q.get("symbol")), None)
        if p == "/api/v3/time":
            return 200, {"serverTime": epoch(self.clock.now()) * 1000}
        if p == "/api/v3/account":
            return 200, {"uid": 424242, "canTrade": True, "accountType": "SPOT", "permissions": ["SPOT"],
                         "balances": [{"asset": "USDT", "free": "10000", "locked": "0"}] + [{"asset": INSTRUMENTS[s].base, "free": ds(1 + self.pos.get(s, D0)), "locked": "0"} for s in ("BTC/USDT", "ETH/USDT", "SOL/USDT")]}
        if p == "/api/v3/exchangeInfo":
            flt = [{"filterType": "PRICE_FILTER", "tickSize": "0.01000000"}, {"filterType": "LOT_SIZE", "stepSize": "0.00001000", "minQty": "0.00001000"},
                   {"filterType": "MARKET_LOT_SIZE", "stepSize": "0.00000000", "minQty": "0.00000000"}, {"filterType": "NOTIONAL", "minNotional": "5.00000000"}]
            return 200, {"symbols": [{"symbol": s, "status": "TRADING", "isSpotTradingAllowed": True, "orderTypes": ["LIMIT", "MARKET"], "filters": flt} for s in json.loads(q["symbols"])]}
        if p == "/api/v3/account/commission":
            return 200, {"standardCommission": {"maker": ds(self.fee_rate), "taker": ds(self.fee_rate)}, "taxCommission": {"maker": "0", "taker": "0"},
                         "discount": {"enabledForAccount": False, "enabledForSymbol": False, "discountAsset": "BNB", "discount": "0.75"}}
        if p == "/api/v3/order" and m == "POST":
            if q["newClientOrderId"] in self.orders:
                return 400, {"code": -2010, "msg": "Duplicate order sent."}
            return 200, self._bn(self.place(q["newClientOrderId"], sym, q["side"], D(q["quantity"]), D(q["price"]) if "price" in q else None))
        if p == "/api/v3/order":
            o = self.orders.get(q.get("origClientOrderId", "")) or by_id.get(q.get("orderId", ""))
            if o is None:
                return 400, {"code": -2013, "msg": "Order does not exist."}
            if m == "DELETE":
                self.cancel(o)
            return 200, self._bn(o)
        if p == "/api/v3/openOrders":
            return 200, [self._bn(o) for o in self.orders.values() if o.state == "OPEN" and o.symbol == sym]
        if p == "/api/v3/myTrades":
            out = []
            for o in self.orders.values():
                for f in o.fills:
                    if o.symbol == sym and q.get("orderId", o.id) == o.id and epoch(f["at"]) * 1000 >= int(q.get("startTime", 0)):
                        fee = f["qty"] * self.fee_rate if o.side == "BUY" else f["qty"] * f["price"] * self.fee_rate
                        out.append({"symbol": q["symbol"], "id": int(f["id"]), "orderId": int(o.id), "price": ds(f["price"]), "qty": ds(f["qty"]), "commission": ds(fee),
                                    "commissionAsset": INSTRUMENTS[sym].base if o.side == "BUY" else "USDT", "time": epoch(f["at"]) * 1000, "isBuyer": o.side == "BUY"})
            return 200, out
        if p == "/api/v3/ticker/bookTicker":
            b, a = self.quote(sym or "BNB/USDT")
            return 200, {"symbol": q["symbol"], "bidPrice": ds(b), "askPrice": ds(a)}
        if p == "/api/v3/klines":
            return 200, [[t * 1000, ds(x), ds(x), ds(x), ds(x), "1", (t + 1800) * 1000 - 1] for t, x in self.bars(sym, int(q["startTime"]) // 1000, int(q["endTime"]) // 1000 + 1)][:1000]
        raise AssertionError(f"unexpected Binance request {m} {p}")

    # --- OANDA ---
    def _transactions(self) -> list[dict]:
        out = []
        for kind, o, at, ref in self.tx:
            sg = 1 if o.side == "BUY" else -1
            if kind == "create":
                out.append({"id": o.id, "type": "LIMIT_ORDER" if o.limit else "MARKET_ORDER", "time": iso(at), "units": ds(sg * o.qty), "clientExtensions": {"id": o.cid}})
            elif kind == "cancel":
                out.append({"id": ref, "type": "ORDER_CANCEL", "time": iso(at), "orderID": o.id, "reason": o.why})
            else:
                b, a = self.quote(o.symbol)
                g = D(1) if o.symbol.endswith("USD") else 1 / ref["price"]
                out.append({"id": ref["id"], "type": "ORDER_FILL", "time": iso(at), "orderID": o.id, "clientOrderID": o.cid, "units": ds(sg * ref["qty"]), "price": ds(ref["price"]), "commission": "0.0000",
                            "gainQuoteHomeConversionFactor": str(g * D("0.995")) if g != 1 else "1", "lossQuoteHomeConversionFactor": str(g * D("1.005")) if g != 1 else "1",
                            "fullPrice": {"bids": [{"price": ds(b)}], "asks": [{"price": ds(a)}]}})
        return sorted(out + self.cash_events, key=lambda t: int(t["id"]))

    def oanda(self, m: str, p: str, q: dict, body: dict):
        p = p.removeprefix("/v3").removeprefix("/accounts/101-001-1-001")
        if p == "/summary":
            return 200, {"account": {"id": "101-001-1-001", "currency": "USD", "balance": "100000", "marginAvailable": "100000", "hedgingEnabled": False, "lastTransactionID": "100", "NAV": "100000"}}
        if p == "/instruments":
            fin = {"longRate": "-0.02", "shortRate": "0.005", "financingDaysOfWeek": [{"dayOfWeek": "WEDNESDAY", "daysCharged": 3}]}
            return 200, {"instruments": [{"name": s, "displayPrecision": 3 if "JPY" in s else 5, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "marginRate": "0.02", "financing": fin} for s in q["instruments"].split(",")]}
        if p == "/orders" and m == "POST":
            o = body["order"]
            u = D(o["units"])
            x = self.place(o["clientExtensions"]["id"], o["instrument"], "BUY" if u > 0 else "SELL", abs(u), D(o["price"]) if "price" in o else None)
            tx = {t["type"]: t for t in self._transactions() if t["id"] == x.id or t.get("orderID") == x.id}
            return 201, {"orderCreateTransaction": tx.get("LIMIT_ORDER") or tx["MARKET_ORDER"]} | ({"orderFillTransaction": tx["ORDER_FILL"]} if "ORDER_FILL" in tx else {})
        if p.startswith("/orders/@"):
            o = self.orders.get(p.split("@")[1].split("/")[0])
            if o is None or o.state != "OPEN":
                return 404, {"errorMessage": "The Order specified does not exist"}
            self.cancel(o)
            return 200, {}
        if p == "/transactions/sinceid":
            tx = self._transactions()
            return 200, {"transactions": [t for t in tx if int(t["id"]) > int(q["id"])], "lastTransactionID": tx[-1]["id"] if tx else "100"}
        if p == "/pendingOrders":
            return 200, {"orders": [{"id": o.id, "clientExtensions": {"id": o.cid}} for o in self.orders.values() if o.state == "OPEN"]}
        if p == "/openPositions":
            return 200, {"positions": [{"instrument": s, "long": {"units": ds(max(v, D0))}, "short": {"units": ds(min(v, D0))}} for s, v in self.pos.items() if v]}
        if p == "/pricing":
            b, a = self.quote(q["instruments"])
            return 200, {"prices": [{"time": iso(self.clock.now()), "tradeable": True, "bids": [{"price": ds(b)}], "asks": [{"price": ds(a)}]}]}
        if p.endswith("/candles"):
            s = p.split("/")[2]
            out = []
            for t, x in self.bars(s, epoch(parse_iso(q["from"])), epoch(self.clock.now()))[:int(q["count"])]:
                b, a = ds(x * (1 - self.hs)), ds(x * (1 + self.hs))
                out.append({"time": iso(from_epoch(t)), "complete": True, "volume": 5, **{k: dict.fromkeys("ohlc", v) for k, v in (("mid", ds(x)), ("bid", b), ("ask", a))}})
            return 200, {"candles": out}
        raise AssertionError(f"unexpected OANDA request {m} {p}")


def reply(request, code: int, body) -> requests.Response:
    r = requests.Response()
    r.status_code, r.reason, r.request, r.url = code, "Mock", request, request.url
    r._content = b"" if body is None else json.dumps(body).encode()
    r.headers["Content-Type"] = "application/json"
    return r

"""OANDA fxTrade Practice through the v20 REST API and requests.

Entries are limit orders at the engine's conservative bound that expire with the entry window, exits are reduce only market
orders. The account must be a netting account in USD, so our lots are strategy lots inside one venue position.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import requests

from ..costs import offline_rules
from ..models import BrokerEvent, BrokerReject, BrokerTimeout, OrderReport, OrderRequest, OrderState, Quote, VenueRules
from ..util import D, D0, ds, epoch, iso
from .common import LIVE_HOSTS, PAPER_HOSTS, AccountInfo, Bar, CashActivity, Eligibility, Redactor, Venue, complete, guard, parse_ts, read

STATE = {"PENDING": OrderState.ACKNOWLEDGED, "TRIGGERED": OrderState.ACKNOWLEDGED, "FILLED": OrderState.FILLED, "CANCELLED": OrderState.CANCELED}
BASE = {"paper": "https://api-fxpractice.oanda.com/v3", "live": "https://api-fxtrade.oanda.com/v3"}


class NotFound(BrokerReject):
    pass


class Oanda(Venue):
    name = "oanda"

    def __init__(self, token: str, account_id: str, *, mode: str = "paper", transport: Any = None):
        super().__init__(mode, Redactor(token))
        self.s = guard(requests.Session(), PAPER_HOSTS["oanda"] if mode == "paper" else LIVE_HOSTS["oanda"], transport)
        self.s.headers.update({"Authorization": f"Bearer {token}", "Accept-Datetime-Format": "RFC3339", "Content-Type": "application/json"})
        self.endpoint, self.account = BASE[mode], account_id

    def _http(self, method: str, path: str, *, params: dict | None = None, body: dict | None = None) -> dict:
        try:
            r = self.s.request(method, f"{self.endpoint}{path}", params=params, json=body, allow_redirects=False)
        except requests.RequestException as e:
            raise BrokerTimeout(self.redact(e)[:200]) from None
        if r.status_code in (408, 429) or r.status_code >= 500:
            raise BrokerTimeout(f"HTTP {r.status_code}")
        try:
            j = r.json()
        except ValueError:
            raise BrokerTimeout(f"HTTP {r.status_code} without a readable body") from None
        if r.status_code == 404:
            raise NotFound(self.redact(j.get("errorMessage", "not found")))
        if r.status_code >= 400:
            raise BrokerReject(self.redact(f"HTTP {r.status_code}: {(j.get('orderRejectTransaction') or {}).get('rejectReason') or j.get('errorMessage')}")[:200])
        return j

    def _get(self, path: str, **params: Any) -> dict:
        return read(lambda: self._http("GET", path, params=params or None))

    @property
    def _acc(self) -> str:
        return f"/accounts/{self.account}"

    # --- account and instruments ---
    def account_info(self) -> AccountInfo:
        a = self._get(f"{self._acc}/summary")["account"]
        self.anchor.setdefault("transaction", str(a["lastTransactionID"]))
        ok = a["currency"] == "USD" and str(a.get("hedgingEnabled")).lower() != "true"
        return AccountInfo(a["id"], a["currency"], D(a["balance"]), D(a["marginAvailable"]), ok, {"hedging": a.get("hedgingEnabled"), "nav": a.get("NAV"),
                                                                                              "requirement": "USD home currency and netting (hedging off)"})

    def eligibility(self, symbols: list[str]) -> list[Eligibility]:
        have = {i["name"]: i for i in self._get(f"{self._acc}/instruments", instruments=",".join(symbols))["instruments"]}
        out = []
        for s in symbols:
            i = have.get(s)
            if i is None:
                out.append(Eligibility(s, False, "not offered to this account"))
                continue
            f, base = i.get("financing") or {}, offline_rules(s)
            known = "longRate" in f
            self._rules[s] = VenueRules(s, "oanda", iso(datetime.now(UTC)), "account instrument record" + ("" if known else "; financing assumed"), True, Decimal(1).scaleb(-int(i["displayPrecision"])),
                                        Decimal(1).scaleb(-int(i["tradeUnitsPrecision"])), D(i["minimumTradeSize"]), D0, "margin", margin_rate=D(i["marginRate"]), slippage_bps=base.slippage_bps,
                                        financing_long=D(f["longRate"]) if known else base.financing_long, financing_short=D(f["shortRate"]) if known else base.financing_short,
                                        accounting_quantum=Decimal("0.0001"), notes="financing days: " + ", ".join(f"{d['dayOfWeek'][:3]} {d['daysCharged']}" for d in f.get("financingDaysOfWeek", [])))
            out.append(Eligibility(s, True))
        return out

    # --- orders ---
    def submit(self, req: OrderRequest) -> BrokerEvent:
        units = ds(req.qty if req.side == "BUY" else -req.qty)
        o: dict[str, Any] = {"instrument": req.symbol, "units": units, "clientExtensions": {"id": req.client_order_id, "tag": "horizonlab"},
                             "positionFill": "REDUCE_ONLY" if req.reduce_only else "DEFAULT"}
        if req.price_bound is not None:
            o |= {"type": "LIMIT", "price": ds(req.price_bound)} | ({"timeInForce": "GTD", "gtdTime": iso(req.expires_at)} if req.expires_at else {"timeInForce": "GTC"})
        else:
            o |= {"type": "MARKET", "timeInForce": "FOK"}
        j = self._http("POST", f"{self._acc}/orders", body={"order": o})
        c = j.get("orderCreateTransaction") or {}
        self.saw("CREATED")
        if j.get("orderCancelTransaction") and not j.get("orderFillTransaction"):
            self.saw("CANCELLED")
            why = j["orderCancelTransaction"].get("reason", "cancelled")
            raise BrokerReject(f"cancelled at once: {why}")
        return BrokerEvent("ACK", req.client_order_id, parse_ts(c["time"]) if c else datetime.now(UTC), c.get("id"))

    def cancel(self, client_order_id: str) -> None:
        try:
            self._http("PUT", f"{self._acc}/orders/@{client_order_id}/cancel")
        except BrokerReject:
            return                                        # already filled or gone: the next lookup shows the truth

    def _since(self) -> list[dict]:
        """Every transaction after the account state at which this run started."""
        out, last = [], self.anchor["transaction"]
        while True:
            j = self._get(f"{self._acc}/transactions/sinceid", id=last)
            page = j.get("transactions", [])
            out += page
            if not page or page[-1]["id"] == j.get("lastTransactionID"):
                return out
            last = page[-1]["id"]

    def lookup(self, client_order_id: str) -> OrderReport | None:
        """Client ids of finished orders are found through the transaction log, which never forgets."""
        create = end = None
        fills: list[BrokerEvent] = []
        for t in self._since():
            if t["type"].endswith("_ORDER") and (t.get("clientExtensions") or {}).get("id") == client_order_id:
                create = t
            elif t["type"] == "ORDER_FILL" and create is not None and t["orderID"] == create["id"]:
                fills.append(self._fill(t, client_order_id))
            elif t["type"] == "ORDER_CANCEL" and create is not None and t["orderID"] == create["id"]:
                end = t
        if create is None:
            return None
        filled = sum((f.qty for f in fills), D0)
        st = OrderState.FILLED if filled >= abs(D(create["units"])) else (OrderState.EXPIRED if end.get("reason") == "TIME_IN_FORCE_EXPIRED" else OrderState.CANCELED) if end else \
            OrderState.PARTIALLY_FILLED if filled else OrderState.ACKNOWLEDGED
        self.saw({OrderState.ACKNOWLEDGED: "PENDING", OrderState.FILLED: "FILLED", OrderState.PARTIALLY_FILLED: "PARTIAL"}.get(st, f"CANCELLED ({(end or {}).get('reason')})"))
        return complete(OrderReport(client_order_id, create["id"], st, fills), filled)

    def _fill(self, t: dict, cid: str) -> BrokerEvent:
        px, u = D(t["price"]), D(t["units"])
        fp = t.get("fullPrice") or {}
        b, a = (fp.get("closeoutBid") or (fp.get("bids") or [{}])[0].get("price")), (fp.get("closeoutAsk") or (fp.get("asks") or [{}])[0].get("price"))
        cost = {}
        if a and b:
            a, b = D(a), D(b)
            edge = a if u > 0 else b
            cost = {"mid": (a + b) / 2, "half_spread": (a - b) / 2, "slippage": (px - edge) if u > 0 else (edge - px)}
        g, l = t.get("gainQuoteHomeConversionFactor"), t.get("lossQuoteHomeConversionFactor")
        return BrokerEvent("FILL", cid, parse_ts(t["time"]), t["orderID"], f"oanda:{t['id']}", abs(u), px, D(t.get("commission") or 0), "USD", rate_gain=D(g) if g else None,
                           rate_loss=D(l) if l else None, **cost)

    def recent_fills(self, since: datetime) -> list[BrokerEvent]:
        tx = self._since()
        cid = {t["id"]: (t.get("clientExtensions") or {}).get("id") or f"foreign-{t['id']}" for t in tx if t["type"].endswith("_ORDER")}
        return [self._fill(t, t.get("clientOrderID") or cid.get(t["orderID"], f"foreign-{t['orderID']}")) for t in tx if t["type"] == "ORDER_FILL"]

    def open_orders(self) -> list[str]:
        return [(o.get("clientExtensions") or {}).get("id") or f"foreign-{o['id']}" for o in self._get(f"{self._acc}/pendingOrders")["orders"]]

    def positions(self) -> dict[str, Decimal]:
        return {p["instrument"]: D(p["long"]["units"]) + D(p["short"]["units"]) for p in self._get(f"{self._acc}/openPositions")["positions"]}

    def cash_activities(self, since: datetime) -> list[CashActivity]:
        return [CashActivity(f"oanda:{t['id']}:{p['instrument']}", "financing", p["instrument"], D(p["financing"]), parse_ts(t["time"]), {"transaction": t["id"]})
                for t in self._since() if t["type"] == "DAILY_FINANCING" for p in t.get("positionFinancings", []) if D(p["financing"]) != 0]

    # --- market data ---
    def quote(self, symbol: str) -> Quote:
        p = self._get(f"{self._acc}/pricing", instruments=symbol)["prices"][0]
        if p.get("tradeable") is False or not p.get("bids") or not p.get("asks"):
            raise BrokerTimeout("the instrument is not tradeable now")
        b, a = D(p["bids"][0]["price"]), D(p["asks"][0]["price"])
        x = Quote(symbol, parse_ts(p["time"]), b, a, (a + b) / 2, "oanda practice pricing" if self.mode == "paper" else "oanda pricing", simulated_spread=False)
        self.last_quote[symbol] = x
        return x

    def bars(self, symbol: str, start: datetime, end: datetime) -> list[Bar]:
        out, t = [], epoch(start)
        while t < epoch(end):
            j = self._get(f"/instruments/{symbol}/candles", price="MBA", granularity="M30", **{"from": iso(datetime.fromtimestamp(t, UTC)), "count": 5000})
            c = j["candles"]
            for x in c:
                o = epoch(parse_ts(x["time"]))
                if x["complete"] and o + 1800 <= epoch(end):
                    m, b, a = x["mid"], x["bid"], x["ask"]
                    out.append(Bar(o, o + 1800, m["o"], m["h"], m["l"], m["c"], str(x["volume"]), b["o"], a["o"], b["c"], a["c"]))
            if len(c) < 5000:
                break
            t = epoch(parse_ts(c[-1]["time"])) + 1800
        return out

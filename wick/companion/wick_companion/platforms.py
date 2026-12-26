"""Every platform that Wick can connect to, and the router that lets one bot trade at several of them.

- Coins: Binance.US and Binance.com, real money. See exchange.py.
- Currencies: OANDA, practice account and real money. The same interface, two addresses.
- Shares and funds: Alpaca's paper account. Alpaca must approve an app before other people may trade real money with it, so the
  address for real money is not in this program.
"""
from __future__ import annotations

import json
import time
import urllib.parse
from collections.abc import Callable
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from .bots import FX, kind
from .desk import D
from .feeds import alpaca_head
from .exchange import Account, BadKey, BinanceCom, BinanceUS, LiveBroker, NoAnswer, Refusal, Rule, Seen, http
from .rules import Bars
from .simulator import SimBroker, connect


class _Json:
    """What the two platforms with a plain JSON interface share."""
    key, name, url = "", "", ""
    keys_url = fees_url = where = fees = cost = ""
    QUOTE = "USD"
    practice = prices = netting = False
    kinds: tuple[str, ...] = ()
    first, unit, first_qty = "", "", None
    sure_s, patience_s = 60.0, 20.0
    account_why = ""

    def __init__(self, key: str = "", secret: str = "", send: Callable[..., tuple[int, bytes]] = http, now: Callable[[], float] = time.time):
        self._key, self._secret, self._send, self.now = key, secret, send, now

    def _head(self) -> dict[str, str]:
        raise NotImplementedError

    def _ask(self, method: str, path: str, body: dict[str, Any] | None = None, **q: Any) -> Any:
        code, raw = self._send(method, self.url + path + ("?" + urllib.parse.urlencode(q) if q else ""), {**self._head(), "Content-Type": "application/json"}, json.dumps(body).encode() if body is not None else None)
        try:
            m = json.loads(raw, parse_float=D) if raw else {}
        except ValueError:
            m = None
        if 200 <= code < 300 and m is not None:
            return m
        said = str(self._said(m) if isinstance(m, dict) else "")[:160]
        if code == 401:
            raise BadKey(f"{self.name} did not accept the key" + (f": {said}" if said else ""))
        if code == 404:
            raise Missing(said or "not found")
        if code >= 500 or code in (408, 429) or m is None:
            raise NoAnswer(f"{code} {said}")
        raise Refusal(said or f"error {code}")

    @staticmethod
    def _said(m: dict[str, Any]) -> str:
        return m.get("message") or m.get("errorMessage") or ""

    def serves(self, symbol: str) -> bool:
        return kind(symbol) in self.kinds

    def asset(self, symbol: str) -> str:
        return symbol

    def fee_rate(self, symbol: str) -> Decimal:
        return D(0)

    def quotes(self, symbols: tuple[str, ...]) -> dict[str, tuple[Decimal, Decimal]]:
        return {}

    def bars(self, symbol: str, size: str) -> Bars | None:
        return None


class Missing(Refusal):
    pass


class Oanda(_Json):
    """Currencies. One unit is one euro, pound or dollar, so the smallest order is worth about one dollar."""
    key, name, url = "oanda", "OANDA", "https://api-fxtrade.oanda.com/v3"
    keys_url, fees_url = "https://hub.oanda.com/", "https://www.oanda.com/us-en/trading/spreads-margin/"
    where = "For customers of OANDA with a v20 account in US dollars"
    fees = "No commission on a standard account. The cost is the gap between both prices, and interest for each night"
    cost = "No commission. The cost is the gap between both prices, and interest for each night"
    prices = netting = True
    kinds, first, unit, first_qty = ("fx",), "EUR/USD", "euro", D(1)
    acc = ""

    def _head(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}", "Accept-Datetime-Format": "RFC3339"}

    @staticmethod
    def _said(m: dict[str, Any]) -> str:
        return (m.get("orderRejectTransaction") or {}).get("rejectReason", "").replace("_", " ").capitalize() or m.get("errorMessage", "")

    @property
    def _acc(self) -> str:
        """An account in US dollars, one without open trades if there is one. The choice is made once, when the owner connects, and
        is kept with the token. Accounts of MetaTrader can't be used through this interface."""
        if not self.acc and self._secret[:1].isdigit():
            self.acc = f"/accounts/{self._secret}"
        if not self.acc:
            rows = [a["id"] for a in self._ask("GET", "/accounts")["accounts"] if "MT4" not in (a.get("tags") or [])]
            usd = sorted((bool(a.get("openTradeCount")), n, i) for n, i in enumerate(rows) if (a := self._ask("GET", f"/accounts/{i}/summary")["account"])["currency"] == "USD")
            if not usd:
                raise Refusal("OANDA shows no v20 account in US dollars for this key")
            self.acc = f"/accounts/{usd[0][2]}"
            self._secret = usd[0][2]
        return self.acc

    @staticmethod
    def pair(symbol: str) -> str:
        return symbol.replace("/", "_")

    def rules(self) -> dict[str, Rule]:
        have = {i["name"]: i for i in self._ask("GET", self._acc + "/instruments", instruments=",".join(map(self.pair, FX)))["instruments"]}
        return {s: Rule(max(D(1).scaleb(-int(i["tradeUnitsPrecision"])), D(i["minimumTradeSize"])), D(1).scaleb(-int(i["displayPrecision"])), D("0.01")) for s in FX if (i := have.get(self.pair(s)))}

    def quotes(self, symbols: tuple[str, ...]) -> dict[str, tuple[Decimal, Decimal]]:
        """Only pairs that can be traded at this moment."""
        rows = self._ask("GET", self._acc + "/pricing", instruments=",".join(map(self.pair, symbols)))["prices"]
        return {p["instrument"].replace("_", "/"): (D(p["bids"][0]["price"]), D(p["asks"][0]["price"])) for p in rows if p.get("tradeable") is not False and p.get("bids") and p.get("asks")}

    def account(self) -> Account:
        a = self._ask("GET", self._acc + "/summary")["account"]
        rows = self._ask("GET", self._acc + "/openPositions")["positions"]
        # Nothing is borrowed: what is held already counts with its full value, not with OANDA's small deposit for it.
        free = min(D(a["marginAvailable"]), D(a["NAV"]) - D(a["positionValue"]))
        return Account(True, {"USD": max(D(0), free)}, {p["instrument"].replace("_", "/"): D(p["long"]["units"]) + D(p["short"]["units"]) for p in rows})

    # --- orders ---
    def _seen(self, fill: dict[str, Any]) -> Seen:
        """A filled order. The interest of the nights belongs to the trade that ends."""
        n, night = abs(D(fill["units"])), D(0)
        for t in fill.get("tradesClosed") or []:
            night += D(self._ask("GET", f"{self._acc}/trades/{t['tradeID']}")["trade"].get("financing") or 0)
        return Seen(True, n, n * D(fill["price"]), usd_fee=D(fill.get("commission") or 0) - night)

    def _order(self, i: str, symbol: str, units: Decimal, **more: Any) -> dict[str, Any]:
        return self._ask("POST", self._acc + "/orders", {"order": {"instrument": self.pair(symbol), "units": f"{units:f}", "clientExtensions": {"id": i, "tag": "wick-app"}, **more}})

    def _now(self, m: dict[str, Any]) -> Seen:
        if f := m.get("orderFillTransaction"):
            return self._seen(f)
        if c := m.get("orderCancelTransaction"):
            return Seen(True, D(0), D(0), reason=self._why(c.get("reason", "")))
        raise NoAnswer("neither filled nor cancelled")

    @staticmethod
    def _why(x: str) -> str:
        return {"BOUNDS_VIOLATION": "The price moved too far", "MARKET_HALTED": "The currency market is closed", "INSUFFICIENT_MARGIN": "Not enough money in the account"}.get(x, x.replace("_", " ").capitalize())

    def buy(self, i: str, symbol: str, qty: Decimal, most: Decimal) -> Seen:
        return self._now(self._order(i, symbol, qty, type="MARKET", timeInForce="FOK", priceBound=f"{most:f}", positionFill="DEFAULT"))

    def sell(self, i: str, symbol: str, qty: Decimal) -> Seen:
        """Can only make a position smaller, never go short."""
        return self._now(self._order(i, symbol, -qty, type="MARKET", timeInForce="FOK", positionFill="REDUCE_ONLY"))

    def stop(self, i: str, symbol: str, qty: Decimal, at: Decimal, least: Decimal) -> Seen:
        m = self._order(i, symbol, -qty, type="STOP", timeInForce="GTC", price=f"{at:f}", priceBound=f"{least:f}", positionFill="REDUCE_ONLY", triggerCondition="DEFAULT")
        return self._now(m) if m.get("orderFillTransaction") or m.get("orderCancelTransaction") else Seen(False, D(0), D(0))

    def find(self, i: str, symbol: str) -> Seen | None:
        try:
            o = self._ask("GET", f"{self._acc}/orders/@{urllib.parse.quote(i)}")["order"]
        except Missing:
            return None
        if o["state"] == "PENDING":
            return Seen(False, D(0), D(0))
        if o["state"] == "CANCELLED":
            return Seen(True, D(0), D(0), reason="Cancelled")
        if o["state"] != "FILLED" or "fillingTransactionID" not in o:
            raise NoAnswer("the order is being filled")
        return self._seen(self._ask("GET", f"{self._acc}/transactions/{o['fillingTransactionID']}")["transaction"])

    def cancel(self, i: str, symbol: str) -> None:
        try:
            self._ask("PUT", f"{self._acc}/orders/@{urllib.parse.quote(i)}/cancel")
        except Refusal:
            pass

    def bars(self, symbol: str, size: str) -> Bars | None:
        """Finished candles between bid and ask. A day ends at 17:00 in New York and has the name of the date on which it ends."""
        if size not in ("1d", "1h"):
            return None
        rows = [c for c in self._ask("GET", f"/instruments/{self.pair(symbol)}/candles", granularity="D" if size == "1d" else "H1", count=2500, price="M")["candles"] if c["complete"]]
        if not rows:
            return None
        day = [f"{datetime.fromisoformat(c['time'][:19]) + timedelta(hours=12):%Y-%m-%d}" if size == "1d" else c["time"][:13] + ":00" for c in rows]
        return Bars(day, *(np.array([float(c["mid"][k]) for c in rows]) for k in "hlc"))


class OandaPractice(Oanda):
    key, name, url = "oanda-practice", "OANDA practice", "https://api-fxpractice.oanda.com/v3"
    where = "Free, with OANDA's pretend money"
    practice = True


class AlpacaPaper(_Json):
    key, name, url = "alpaca-practice", "Alpaca paper", "https://paper-api.alpaca.markets"
    keys_url, fees_url = "https://app.alpaca.markets/paper/dashboard/overview", "https://alpaca.markets/support/commission-clearing-fees"
    where = "Free, with Alpaca's pretend money. Also brings the prices of shares"
    fees = cost = "No commission"
    practice = True
    kinds = ("stock",)

    def _head(self) -> dict[str, str]:
        return alpaca_head(self._key, self._secret)

    def rules(self) -> dict[str, Rule]:
        from .bots import FUNDS, SHARES
        out = {}
        for s in (*SHARES, *FUNDS):
            a = self._ask("GET", f"/v2/assets/{s}")
            if a["tradable"]:
                out[s] = Rule(D("0.001") if a["fractionable"] else D(1), D("0.01"), D(1))
        return out

    def account(self) -> Account:
        a = self._ask("GET", "/v2/account")
        good = a["status"] == "ACTIVE" and not a["trading_blocked"] and not a["account_blocked"]
        return Account(good, {"USD": max(D(0), min(D(a["cash"]), D(a["buying_power"])))}, {p["symbol"]: D(p["qty"]) for p in self._ask("GET", "/v2/positions")})

    # --- orders ---
    @staticmethod
    def _seen(o: dict[str, Any]) -> Seen:
        n = D(o["filled_qty"] or 0)
        end = o["status"] in ("filled", "canceled", "expired", "rejected", "replaced", "done_for_day")
        return Seen(end, n, n * D(o["filled_avg_price"] or 0), reason="" if o["status"] == "filled" else {"rejected": "Alpaca refused it"}.get(o["status"], "Not filled in time"))

    def _order(self, i: str, symbol: str, side: str, qty: Decimal, **more: Any) -> Seen:
        return self._seen(self._ask("POST", "/v2/orders", {"symbol": symbol, "side": side, "qty": f"{qty:f}", "client_order_id": i, **more}))

    def buy(self, i: str, symbol: str, qty: Decimal, most: Decimal) -> Seen:
        """Parts of a share need an order for the day. What is still open after a few seconds is cancelled by the broker's thread."""
        return self._order(i, symbol, "buy", qty, type="limit", limit_price=f"{most:f}", time_in_force="day")

    def sell(self, i: str, symbol: str, qty: Decimal) -> Seen:
        return self._order(i, symbol, "sell", qty, type="market", time_in_force="day")

    def stop(self, i: str, symbol: str, qty: Decimal, at: Decimal, least: Decimal) -> Seen:
        """For whole shares the stop stays until it is lifted. With a part of a share it lasts one day, and Wick sets it again."""
        return self._order(i, symbol, "sell", qty, type="stop", stop_price=f"{at:f}", time_in_force="gtc" if qty == int(qty) else "day")

    def _one(self, i: str) -> dict[str, Any]:
        return self._ask("GET", "/v2/orders:by_client_order_id", client_order_id=i)

    def find(self, i: str, symbol: str) -> Seen | None:
        try:
            return self._seen(self._one(i))
        except Missing:
            return None

    def cancel(self, i: str, symbol: str) -> None:
        try:
            self._ask("DELETE", f"/v2/orders/{self._one(i)['id']}")
        except Refusal:
            pass


PLATFORMS: dict[str, Any] = {x.key: x for x in (BinanceUS, BinanceCom, Oanda, OandaPractice)}            # without AlpacaPaper for now, see feeds.OFF
PRACTICE_URLS = ("https://api-fxpractice.oanda.com/v3", "https://paper-api.alpaca.markets")


def is_practice(broker: Any) -> bool:
    """Pretend money for sure: the simulated broker, or a platform whose address is one of the two practice addresses."""
    return type(broker) is SimBroker or (isinstance(broker, LiveBroker) and broker.exchange.practice and broker.exchange.url in PRACTICE_URLS)


class Router:
    """One bot, several platforms. Each order goes to the platform of its market, and all reports come back in one numbered list.

    It has the methods of a broker. Every platform keeps its own records and its own thread, so a slow one never delays another.
    """

    def __init__(self, path: Path | str, parts: list[LiveBroker], rest: SimBroker | None = None):
        self.parts, self.rest = parts, rest
        self.db = connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS reports(n INTEGER PRIMARY KEY AUTOINCREMENT, part TEXT, k INT, exec_id TEXT UNIQUE, client_id TEXT, kind TEXT, qty TEXT, price TEXT, fee TEXT, reason TEXT)")

    @property
    def all(self) -> list[tuple[str, Any]]:
        return [*((p.exchange.key, p) for p in self.parts), *([("simulated", self.rest)] if self.rest else [])]

    def of(self, symbol: str) -> Any:
        """The broker for this market."""
        for p in self.parts:
            if p.exchange.serves(symbol):
                return p
        if self.rest is None:
            raise KeyError(f"no platform for {symbol}")
        return self.rest

    def at(self, symbol: str) -> LiveBroker | None:
        """The platform for this market, or None when the simulated broker serves it."""
        b = self.of(symbol)
        return b if isinstance(b, LiveBroker) else None

    def submit(self, client_id: str, side: str, symbol: str, qty: Decimal, price: Decimal, step: str = "") -> None:
        b = self.of(symbol)
        b.submit(client_id, side, symbol, qty, price, *([step] if isinstance(b, LiveBroker) else []))

    def work(self) -> None:
        for _, b in self.all:
            b.work()

    def step(self) -> None:
        for p in self.parts:
            p.step()

    def lookup(self, client_id: str) -> Any:
        return next((o for _, b in self.all if (o := b.lookup(client_id)) is not None), None)

    def reports(self, after: int) -> list[Any]:
        for name, b in self.all:
            k = self.db.execute("SELECT COALESCE(MAX(k),0) FROM reports WHERE part=?", (name,)).fetchone()[0]
            for r in b.reports(k):                      # each one is stored with its place at once, so none is lost or taken twice
                self.db.execute("INSERT INTO reports(part,k,exec_id,client_id,kind,qty,price,fee,reason) VALUES(?,?,?,?,?,?,?,?,?)", (name, r["n"], r["exec_id"], r["client_id"], r["kind"], r["qty"], r["price"], r["fee"], r["reason"]))
        return self.db.execute("SELECT * FROM reports WHERE n>? ORDER BY n", (after,)).fetchall()

    @property
    def problem(self) -> str:
        return next((p.problem for p in self.parts if p.problem), "")

    def close(self) -> None:
        for p in self.parts:
            p.close()
        if self.rest:
            self.rest.db.close()
        self.db.close()


class Venue:
    """The app's feeds, with the platform's own prices and candles where it has them."""

    def __init__(self, feeds: Any, router: Router):
        self.feeds, self.router = feeds, router

    def __getattr__(self, name: str) -> Any:
        return getattr(self.feeds, name)

    def _own(self, s: str) -> LiveBroker | None:
        b = self.router.at(s)
        return b if b and b.exchange.prices else None

    def _with(self, base: dict[str, Any], what: str) -> dict[str, Any]:
        return {**base, **{s: x for p in self.router.parts for s, x in list(getattr(p, what).items())}}

    @property
    def quotes(self) -> dict[str, Any]:
        own = {s for p in self.router.parts if p.exchange.prices for s in p.symbols}
        return self._with({s: q for s, q in self.feeds.quotes.items() if s not in own}, "quotes")

    @property
    def bars(self) -> dict[str, Bars]:
        """Coins are ruled by the app's own days everywhere. Currencies wait for the platform's days: no order at a platform ever rests on
        the reference rates of the European Central Bank."""
        return self._with({s: b for s, b in self.feeds.bars.items() if kind(s) != "fx" or self._own(s) is None}, "days")

    @property
    def hours(self) -> dict[str, Bars]:
        return self._with(self.feeds.hours, "hours")

    def source(self, s: str) -> dict[str, str] | None:
        b = self._own(s)
        return {"name": b.exchange.name, "url": b.exchange.fees_url, "note": "Live bid and ask of your platform."} if b else None

    def why_not(self, s: str) -> str:
        b = self._own(s)
        if b is None:
            return self.feeds.why_not(s)
        q = b.quotes.get(s)
        old = (self.now() - q.at).total_seconds() if q else 1e9
        if b.problem and old > 20:
            return b.problem
        if kind(s) == "fx" and old > 60 and b.asked_prices:
            return "The currency market is closed"
        return "Waiting for the first price" if q is None else "The price is too old" if old > 60 else ""

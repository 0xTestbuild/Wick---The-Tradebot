"""Exchanges for coins behind one small interface, and the broker that works with any platform. More platforms are in platforms.py.

An Exchange knows the addresses, the signature and the words of one exchange, and nothing else. LiveBroker keeps every order in its
own records, sends it at most once, and asks when an answer is missing. It has the same methods as the simulated broker.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Any

from . import pace
from .bots import CRYPTO, kind
from .desk import D, EXPIRED, FILLED, PARTIAL, PENDING, REJECTED, UNKNOWN
from .feeds import Quote, trust
from .rules import Bars
from .simulator import connect

SLIP = D("0.005")               # a purchase is a limit order at most this much above the price that the owner saw
GAP = D("0.03")                 # the resting stop sells down to this much below the stop price
WINDOW_MS = 5000                # the exchange itself refuses an order that arrives later than this
SURE_S = 12.0                   # so an order that is unknown after this long never arrived


class Refusal(RuntimeError):
    """The exchange said no. The order does not exist."""


class NoAnswer(RuntimeError):
    """Nobody knows whether the request arrived."""


class BadKey(RuntimeError):
    """The key was not accepted."""


@dataclass(frozen=True)
class Rule:
    step: Decimal               # quantities are multiples of this
    tick: Decimal               # prices are multiples of this
    least: Decimal              # smallest value of an order in dollars


@dataclass(frozen=True)
class Seen:
    """An order as the exchange describes it. Everything is a total since the order began."""
    done: bool                  # nothing more will happen to it
    filled: Decimal             # coins traded, before fees
    value: Decimal              # dollars traded, before fees
    coin_fee: Decimal = D(0)    # fee taken in coins
    usd_fee: Decimal = D(0)     # fee taken in dollars, or its value when it was taken in something else
    reason: str = ""


@dataclass(frozen=True)
class Account:
    trades: bool
    free: dict[str, Decimal] = field(default_factory=dict)
    total: dict[str, Decimal] = field(default_factory=dict)


def http(method: str, url: str, headers: dict[str, str], body: bytes | None = None, wait: float = 8) -> tuple[int, bytes]:
    if not url.startswith("https://"):
        raise ValueError("only https")
    r = urllib.request.Request(url, data=body, headers={"User-Agent": "Wick-Companion", **headers}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=wait, context=trust()) as a:
            return a.status, a.read(20_000_000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(1_000_000)
    except OSError as e:
        raise NoAnswer(type(e).__name__) from None


def down(x: Decimal, step: Decimal) -> Decimal:
    return (x / step).to_integral_value(ROUND_DOWN) * step


class Binance:
    """The interface that Binance.US and Binance.com share."""
    key, name, url = "", "", ""
    keys_url = fees_url = where = fees = ""
    QUOTE = "USD"
    practice, prices, netting = False, True, False      # real money; brings its own prices; holdings of other programs stay apart
    kinds, cost = ("crypto",), ""
    first, unit, first_qty = "BTC/USD", "BTC", None     # what the owner's first small trade buys
    sure_s, patience_s = SURE_S, 20.0

    def __init__(self, key: str = "", secret: str = "", send: Callable[..., tuple[int, bytes]] = http, now: Callable[[], float] = time.time):
        self._key, self._secret, self._send, self.now = key, secret, send, now
        self.shift = 0          # the exchange's clock minus ours, in milliseconds

    def serves(self, symbol: str) -> bool:
        return kind(symbol) in self.kinds

    def asset(self, symbol: str) -> str:
        return symbol[:-4]

    def bars(self, symbol: str, size: str) -> Bars | None:
        """The rules keep reading Alpaca's bars for coins, the ones that the rules were tested with."""
        return None

    def pair(self, symbol: str) -> str:
        return symbol[:-4] + self.QUOTE

    def _ask(self, method: str, path: str, q: dict[str, Any], signed: bool = True, again: bool = True) -> Any:
        head = {}
        x = dict(q)
        if signed:
            x |= {"recvWindow": WINDOW_MS, "timestamp": int(self.now() * 1000) + self.shift}
            head["X-MBX-APIKEY"] = self._key
        text = urllib.parse.urlencode(x)
        if signed:
            text += "&signature=" + hmac.new(self._secret.encode(), text.encode(), hashlib.sha256).hexdigest()
        code, raw = self._send(method, f"{self.url}{path}" + ("?" + text if text else ""), head)
        try:
            m = json.loads(raw, parse_float=D)
        except ValueError:
            m = {}
        if code == 200:
            return m
        n, said = (m.get("code"), str(m.get("msg", ""))[:120]) if isinstance(m, dict) else (None, "")
        if n == -1021 and again:                        # our clock is off. The request was refused, so it may be sent again
            self.shift = int(self._ask("GET", "/api/v3/time", {}, signed=False)["serverTime"]) - int(self.now() * 1000)
            return self._ask(method, path, q, signed, again=False)
        if code == 401 or n in (-2014, -2015, -1022):
            raise BadKey(f"{self.name} did not accept the key: {said}")
        if code >= 500 or n in (-1000, -1001, -1006, -1007) or code == 418 or n is None:
            raise NoAnswer(f"{code} {said}")
        raise Refusal(said or f"error {code}")

    # --- questions that need no key ---
    def rules(self) -> dict[str, Rule]:
        out = {}
        have = {s["symbol"]: s for s in self._ask("GET", "/api/v3/exchangeInfo", {}, signed=False)["symbols"]}
        for s in CRYPTO:
            x = have.get(self.pair(s))
            if x and x["status"] == "TRADING" and {"LIMIT", "MARKET", "STOP_LOSS_LIMIT"} <= set(x["orderTypes"]):
                f = {y["filterType"]: y for y in x["filters"]}
                least = f.get("MIN_NOTIONAL") or f.get("NOTIONAL") or {}
                out[s] = Rule(D(f["LOT_SIZE"]["stepSize"]).normalize(), D(f["PRICE_FILTER"]["tickSize"]).normalize(), D(least.get("minNotional", "1")))
        return out

    def quotes(self, symbols: tuple[str, ...]) -> dict[str, tuple[Decimal, Decimal]]:
        by = {self.pair(s): s for s in symbols}
        rows = self._ask("GET", "/api/v3/ticker/bookTicker", {"symbols": json.dumps(list(by), separators=(",", ":"))}, signed=False)
        return {by[r["symbol"]]: (D(r["bidPrice"]), D(r["askPrice"])) for r in rows if D(r["bidPrice"]) > 0 and D(r["askPrice"]) >= D(r["bidPrice"])}

    # --- the owner's account ---
    def account(self) -> Account:
        m = self._ask("GET", "/api/v3/account", {})
        rows = [(b["asset"], D(b["free"]), D(b["locked"])) for b in m["balances"]]
        return Account(bool(m["canTrade"]), {a: f for a, f, _ in rows if f}, {a: f + x for a, f, x in rows if f + x})

    def fee_rate(self, symbol: str) -> Decimal:
        """The larger of the account's own rates for a purchase and a sale that fill at once."""
        m = self._ask("GET", "/api/v3/account/commission", {"symbol": self.pair(symbol)})
        parts = [m.get(k) or {} for k in ("standardCommission", "specialCommission", "taxCommission")]
        return max(sum((D(p.get("taker", 0)) + D(p.get(side, 0)) for p in parts), D(0)) for side in ("buyer", "seller"))

    # --- orders ---
    def _order(self, m: dict[str, Any], symbol: str, reason: str = "") -> Seen:
        filled, value = D(m["executedQty"]), D(m["cummulativeQuoteQty"])
        coin = usd = D(0)
        if filled:
            fills = m.get("fills")
            if fills is None:
                fills = self._ask("GET", "/api/v3/myTrades", {"symbol": self.pair(symbol), "orderId": m["orderId"]})
            if sum((D(f["qty"]) for f in fills), D(0)) != filled:
                raise NoAnswer("the list of fills is not complete yet")
            for f in fills:
                c, a = D(f["commission"]), f["commissionAsset"]
                if a == symbol[:-4]:
                    coin += c
                elif a == self.QUOTE:
                    usd += c
                elif c:                                 # a fee in another coin is counted with its value in dollars
                    usd += c * D(self._ask("GET", "/api/v3/ticker/bookTicker", {"symbol": a + self.QUOTE}, signed=False)["askPrice"])
        return Seen(m["status"] in ("FILLED", "CANCELED", "EXPIRED", "EXPIRED_IN_MATCH", "REJECTED"), filled, value, coin, usd, reason or ("" if m["status"] in ("FILLED", "NEW", "PARTIALLY_FILLED") else "The price moved too far"))

    def buy(self, i: str, symbol: str, qty: Decimal, most: Decimal) -> Seen:
        """At most this price, now or not at all."""
        return self._order(self._ask("POST", "/api/v3/order", {"symbol": self.pair(symbol), "side": "BUY", "type": "LIMIT", "timeInForce": "IOC", "quantity": f"{qty:f}", "price": f"{most:f}", "newClientOrderId": i, "newOrderRespType": "FULL"}), symbol)

    def sell(self, i: str, symbol: str, qty: Decimal) -> Seen:
        return self._order(self._ask("POST", "/api/v3/order", {"symbol": self.pair(symbol), "side": "SELL", "type": "MARKET", "quantity": f"{qty:f}", "newClientOrderId": i, "newOrderRespType": "FULL"}), symbol)

    def stop(self, i: str, symbol: str, qty: Decimal, at: Decimal, least: Decimal) -> Seen:
        """Rests at the exchange and also works while this computer is off."""
        self._ask("POST", "/api/v3/order", {"symbol": self.pair(symbol), "side": "SELL", "type": "STOP_LOSS_LIMIT", "timeInForce": "GTC", "quantity": f"{qty:f}", "stopPrice": f"{at:f}", "price": f"{least:f}", "newClientOrderId": i})
        return Seen(False, D(0), D(0))

    def find(self, i: str, symbol: str) -> Seen | None:
        try:
            m = self._ask("GET", "/api/v3/order", {"symbol": self.pair(symbol), "origClientOrderId": i})
        except Refusal as e:
            if "does not exist" in str(e).lower():
                return None
            raise NoAnswer(str(e)) from None
        return self._order(m, symbol)

    def cancel(self, i: str, symbol: str) -> None:
        """Ask for the end of an order. What became of it is read with find()."""
        try:
            self._ask("DELETE", "/api/v3/order", {"symbol": self.pair(symbol), "origClientOrderId": i})
        except Refusal:
            pass


class BinanceUS(Binance):
    key, name, url = "binance-us", "Binance.US", "https://api.binance.us"
    keys_url, fees_url = "https://www.binance.us/settings/api-management", "https://www.binance.us/fees"
    where = "For residents of the United States, not in every state"
    fees = "0.02% or less per order (binance.us/fees, read on December 23, 2026)"


class BinanceCom(Binance):
    key, name, url, QUOTE = "binance", "Binance.com", "https://api.binance.com", "USDT"
    keys_url, fees_url = "https://www.binance.com/en/my/settings/api-management", "https://www.binance.com/en/fee/trading"
    where = "Outside the United States, where Binance.com serves your country"
    fees = "0.10% per order (binance.com/en/fee/trading, read on December 23, 2026)"


class LiveBroker:
    """Orders at a real exchange. The program writes an order down, a second thread sends it, so a slow network never holds up a pause.

    An order is marked as sent before it leaves. After a crash or a lost answer it is looked up, never sent again.
    """
    NEW, SENT, OPEN, DONE = "NEW", "SENT", "OPEN", "DONE"

    def __init__(self, path: Path | str, exchange: Binance, symbols: tuple[str, ...], allow: Callable[[Any], None], unlocked: bool = False, *, hourly: tuple[str, ...] = (), clock: Callable[[], float] = pace.now, start: bool = True):
        self.exchange, self.symbols, self.allow, self.clock, self.unlocked = exchange, symbols, allow, clock, unlocked
        self.db, self.lock = connect(path), threading.RLock()
        self.db.execute("CREATE TABLE IF NOT EXISTS orders(client_id TEXT PRIMARY KEY, side TEXT, symbol TEXT, qty TEXT, price TEXT, state TEXT, step TEXT, sent TEXT, filled TEXT, value TEXT, coin_fee TEXT, usd_fee TEXT, given TEXT, cancel INT, out TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS dust(symbol TEXT PRIMARY KEY, qty TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS reports(n INTEGER PRIMARY KEY AUTOINCREMENT, exec_id TEXT UNIQUE, client_id TEXT, kind TEXT, qty TEXT, price TEXT, fee TEXT, reason TEXT)")
        self.rules: dict[str, Rule] = {}
        self.rates: dict[str, Decimal] = {}
        self.quotes: dict[str, Quote] = {}
        self.days: dict[str, Bars] = {}                 # the platform's own candles, where it has them
        self.hours: dict[str, Bars] = {}
        self.hourly = hourly                            # markets whose rule looks at hours
        self.asked_prices = False                       # did the platform ever answer the question for prices?
        self.money: Account | None = None
        self.money_at = -1.0                            # clock time of the last look at the balances
        self._bad: dict[str, str] = {}
        self._due: dict[str, float] = {}
        self._asked: dict[str, float] = {}              # since when an order's fate is unknown
        self._open: dict[str, float] = {}               # since when an order is waiting at the platform
        self._end, self._wake = threading.Event(), threading.Event()
        self.rounds = 0
        self.thread = threading.Thread(target=self._loop, daemon=True, name="exchange") if start else None
        if self.thread:
            self.thread.start()

    # --- the same methods as the simulated broker ---
    def submit(self, client_id: str, side: str, symbol: str, qty: Decimal, price: Decimal, step: str = "") -> None:
        self.allow(self)
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?,?,?,?,'0','0','0','0','0',0,'0')", (client_id, side, symbol, str(qty), str(price), PENDING, self.NEW, step or side))
        self._wake.set()

    def work(self) -> None:
        """The second thread does the work."""

    def reports(self, after: int) -> list[Any]:
        with self.lock:
            return self.db.execute("SELECT * FROM reports WHERE n>? ORDER BY n", (after,)).fetchall()

    def lookup(self, client_id: str) -> Any:
        with self.lock:
            return self.db.execute("SELECT * FROM orders WHERE client_id=?", (client_id,)).fetchone()

    # --- rests that are smaller than one step ---
    def dust(self, symbol: str) -> Decimal:
        with self.lock:
            r = self.db.execute("SELECT qty FROM dust WHERE symbol=?", (symbol,)).fetchone()
        return D(r[0]) if r else D(0)

    def _dust(self, symbol: str, qty: Decimal) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO dust VALUES(?,?)", (symbol, str(qty)))

    # --- the resting stop ---
    def stop_of(self, symbol: str) -> Any:
        with self.lock:
            return self.db.execute("SELECT * FROM orders WHERE symbol=? AND sent='STOP' AND step!='DONE'", (symbol,)).fetchone()

    def lift(self, symbol: str) -> None:
        with self.lock:
            self.db.execute("UPDATE orders SET cancel=1 WHERE symbol=? AND sent='STOP' AND step!='DONE'", (symbol,))
        self._wake.set()

    def close(self) -> None:
        self._end.set()
        self._wake.set()
        if self.thread:
            self.thread.join(20)
        self.db.close()

    # --- the second thread ---
    def _loop(self) -> None:
        while not self._end.is_set():
            pace.wait(self._end)
            self._wake.clear()
            self.step()
            self.rounds += 1
            self._wake.wait(1)

    def _every(self, what: str, seconds: float) -> bool:
        if self.clock() < self._due.get(what, -1e9):
            return False
        self._due[what] = self.clock() + seconds
        return True

    def _try(self, what: str, do: Callable[[], None]) -> bool:
        """A failure is remembered until the same thing works again, and never ends the thread."""
        try:
            self.allow(self)
            do()
            self._bad.pop(what, None)
            return True
        except (BadKey, Refusal) as e:
            self._bad[what] = str(e)
        except NoAnswer:
            self._bad[what] = f"No answer from {self.exchange.name}"
        except Exception as e:                          # an answer in an unknown shape
            self._bad[what] = f"{self.exchange.name} answered in an unexpected way ({type(e).__name__})"
        return False

    @property
    def problem(self) -> str:
        """Why the connection does not work now, or an empty text."""
        return next(iter(list(self._bad.values())), "")

    def _rules(self) -> None:
        self.rules = self.exchange.rules()

    def _quotes(self) -> None:
        at = datetime.fromtimestamp(self.exchange.now(), timezone.utc)
        for s, (b, a) in self.exchange.quotes(self.symbols).items():
            self.quotes[s] = Quote(b, a, at, kind(s))
        self.asked_prices = True

    def _money(self) -> None:
        began = self.clock()
        self.money = self.exchange.account()
        self.money_at = began

    def _rate(self, s: str) -> None:
        self.rates[s] = self.exchange.fee_rate(s)

    def _bars(self, s: str) -> None:
        for where, size in ((self.days, "1d"), *(((self.hours, "1h"),) if s in self.hourly else ())):
            b, a = self.exchange.bars(s, size), where.get(s)
            if b is not None and (a is None or a.day != b.day):
                where[s] = b

    def step(self) -> None:
        """One round: orders first, then prices, then the balances and fees. What fails is tried again a little later."""
        if self._every("rules", 6 * 3600) and not self._try("rules", self._rules):
            self._due["rules"] = self.clock() + 5
        if self.rules:
            with self.lock:
                rows = self.db.execute("SELECT * FROM orders WHERE step!='DONE' ORDER BY sent='STOP', rowid").fetchall()
            for o in rows:
                self._try("order", lambda o=o: self._order(o))
        if self.exchange.prices and self._every("quotes", 3):
            self._try("quotes", self._quotes)
        if self._every("money", 15):
            self._try("money", self._money)
        if self.exchange.prices:
            wall = self.exchange.now()
            for s in self.symbols:                      # a new candle is read soon after it is complete
                if self._every("bars " + s, 3600 - wall % 3600 + 15) and not self._try("candles", lambda s=s: self._bars(s)):
                    self._due["bars " + s] = self.clock() + 20
        for s in self.symbols:
            if self._every("fee " + s, 6 * 3600) and not self._try("fee", lambda s=s: self._rate(s)):
                self._due["fee " + s] = self.clock() + 30

    def _set(self, i: str, **kw: Any) -> None:
        with self.lock:
            self.db.execute(f"UPDATE orders SET {','.join(k + '=?' for k in kw)} WHERE client_id=?", (*(str(v) if isinstance(v, Decimal) else v for v in kw.values()), i))

    def _report(self, i: str, kind: str, qty: Decimal = D(0), price: Decimal = D(0), fee: Decimal = D(0), reason: str = "", **kw: Any) -> None:
        """The report and the order's new totals are stored in one step."""
        with self.lock:
            n = self.db.execute("SELECT COUNT(*) FROM reports WHERE client_id=?", (i,)).fetchone()[0]
            self.db.execute("BEGIN")
            try:
                self.db.execute("INSERT INTO reports(exec_id,client_id,kind,qty,price,fee,reason) VALUES(?,?,?,?,?,?,?)", (f"{i}/{n + 1}", i, kind, str(qty), str(price), str(fee), reason))
                self._set(i, state=kind, **kw)
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def _order(self, o: Any) -> None:
        i, s, what, e = o["client_id"], o["symbol"], o["sent"], self.exchange
        r = self.rules.get(s)
        if o["step"] == self.NEW:
            if o["cancel"]:
                self._set(i, step=self.DONE, state=EXPIRED)
                return
            if r is None:
                self._report(i, REJECTED, reason=f"{e.name} does not trade this now", step=self.DONE)
                return
            qty, price = D(o["qty"]), D(o["price"])
            if what == "SELL" and (stop := self.stop_of(s)):
                self.lift(s)
                self._order(self.lookup(stop["client_id"]))
                if self.stop_of(s):
                    return                              # the coins are still tied to the stop. Next round
                gone = D(self.lookup(stop["client_id"])["given"])
                if gone >= qty:
                    self._report(i, REJECTED, reason="The stop had already sold it", step=self.DONE)
                    return
                qty -= gone
                self._set(i, qty=qty)
            if what != "BUY":
                q = down(qty + self.dust(s), r.step)    # rests of earlier trades are sold along
                if q * price < r.least * D("1.02"):
                    if what == "STOP":
                        self._set(i, step=self.DONE, state=REJECTED)
                    else:
                        self._report(i, FILLED, qty, D(0), reason="Too small to sell. It stays in your account", step=self.DONE, given=qty)
                        self._dust(s, self.dust(s) + qty)
                    return
            else:
                q = down(qty, r.step)
            self.allow(self)
            self._set(i, step=self.SENT, out=q)         # from here on the order is never sent again
            try:
                if what == "BUY":
                    x = e.buy(i, s, q, down(price * (1 + SLIP), r.tick))
                elif what == "SELL":
                    x = e.sell(i, s, q)
                else:
                    at = down(price, r.tick)
                    x = e.stop(i, s, q, at, down(at * (1 - GAP), r.tick))
            except (Refusal, BadKey) as err:
                if what == "STOP":
                    self._set(i, step=self.DONE, state=REJECTED)
                else:
                    self._report(i, REJECTED, reason=str(err), step=self.DONE)
                if what != "BUY":
                    self._dust(s, D(0))                 # perhaps the owner has moved the rests
                if isinstance(err, BadKey):
                    raise
                return
            except NoAnswer:
                self._asked[i] = self.clock()
                if what != "STOP":
                    self._report(i, UNKNOWN, reason="No reply yet")
                return
            self._set(i, step=self.OPEN)
            self._take(i, x)
            return
        if o["cancel"] and what == "STOP":
            e.cancel(i, s)
        elif o["step"] == self.OPEN:
            if not self._every("order " + i, 5 if what == "STOP" else 1):
                return
            if what != "STOP" and self.clock() - self._open.setdefault(i, self.clock()) > e.patience_s:
                e.cancel(i, s)                          # what the platform could not do at once is not left lying there
        x = e.find(i, s)
        if x is None:
            since = self._asked.setdefault(i, self.clock())
            if self.clock() - since < e.sure_s:
                return
            if o["step"] == self.OPEN:
                raise NoAnswer("a known order is missing")
            if what == "STOP":
                self._set(i, step=self.DONE, state=EXPIRED)
            else:
                self._report(i, EXPIRED, reason=f"{e.name} never got it", step=self.DONE)
            return
        self._asked.pop(i, None)
        if o["step"] == self.SENT:
            self._set(i, step=self.OPEN)
        self._take(i, x)

    def _take(self, i: str, x: Seen) -> None:
        """Turn the totals of the exchange into one report of what is new."""
        o = self.lookup(i)
        new, value = x.filled - D(o["filled"]), x.value - D(o["value"])
        coin, usd = x.coin_fee - D(o["coin_fee"]), x.usd_fee - D(o["usd_fee"])
        qty, given = D(o["qty"]), D(o["given"])
        kept = {"filled": x.filled, "value": x.value, "coin_fee": x.coin_fee, "usd_fee": x.usd_fee}
        if new <= 0 and not x.done:
            if o["state"] == UNKNOWN:
                self._report(i, PENDING)
            return
        price = value / new if new > 0 else D(0)
        # A purchase whose fee is taken in coins brings fewer coins. The fee is booked with its value in dollars.
        got = max(new, D(0)) - (coin if o["side"] == "BUY" else D(0))
        fee = usd + coin * price
        whole = x.done and x.filled > 0 and x.filled >= D(o["out"])
        if o["side"] == "SELL" and got > qty - given > 0:                   # rests of earlier trades were sold along: their money belongs to this sale
            price, got = value / (qty - given), qty - given
        if o["side"] == "SELL" and whole:
            self._dust(o["symbol"], max(D(0), self.dust(o["symbol"]) + qty - x.filled))
        rest = qty - given - got if whole and o["side"] == "SELL" else D(0)
        done = {"step": self.DONE} if x.done else {}
        if not x.done:
            self._report(i, PARTIAL, got, price, fee, given=given + got, **kept)
        elif rest > 0:                                  # less than one step is left. It can't be sold and stays in the account
            self._report(i, PARTIAL, got, price, fee, given=given + got, **kept)
            self._report(i, FILLED, rest, D(0), reason="The rest is too small to sell. It stays in your account", given=given + got + rest, **done)
        elif whole:
            self._report(i, FILLED, got, price, fee, given=given + got, **kept, **done)
        elif new > 0 or o["sent"] != "STOP" or given:
            self._report(i, EXPIRED, got, price, fee, x.reason or "Not filled in time", given=given + got, **kept, **done)
        else:
            self._set(i, state=EXPIRED, **done)

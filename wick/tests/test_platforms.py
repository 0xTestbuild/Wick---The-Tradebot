"""OANDA and Alpaca, tested against simulated ones that speak the real interfaces. No test can reach the internet or a real account."""
import json
import urllib.parse
from datetime import timedelta
from decimal import Decimal as D

import numpy as np
import pytest
from test_app import OK, Settings, World
from wick_companion import app as appmod
from wick_companion import exchange as X
from wick_companion import keys, live, rules
from wick_companion import platforms as P
from wick_companion.bots import BOTS, CRYPTO, FX, kind
from wick_companion.bridge import Bridge
from wick_companion.desk import LiveRefused, Refused

pytestmark = pytest.mark.usefixtures("shares")


class Broken(Exception):
    """An answer with an error code."""


class Fake:
    """fault: lost_request, lost_reply, refuse."""
    HOST = ""

    def __init__(self):
        self.fault, self.up, self.sent, self.orders, self.urls = "", True, [], {}, set()
        self.price, self.held, self.usd = {}, {}, D(100000)

    def __call__(self, method, url, headers, body=None):
        assert url.startswith(self.HOST), url
        u = urllib.parse.urlsplit(url)
        if not self.up:
            raise X.NoAnswer("down")
        if not self.known(headers):
            return 401, b'{"errorMessage":"Insufficient authorization to perform request.","message":"unauthorized."}'
        q = dict(urllib.parse.parse_qsl(u.query))
        lost = ""
        if method == "POST":
            self.sent.append(json.loads(body))
            lost, self.fault = self.fault, ""
            if lost == "lost_request":
                raise X.NoAnswer("lost")
        try:
            code, m = 200, self.answer(method, u.path, q, json.loads(body) if body else None, lost)
        except Broken as e:
            code, m = e.args
        if lost == "lost_reply":
            raise X.NoAnswer("lost")
        return code, json.dumps(m, default=str).encode()


class FakeOanda(Fake):
    HOST = "https://api-fxpractice.oanda.com/v3/"
    ACC = "/v3/accounts/001-001-1-001"

    def __init__(self, host=None):
        super().__init__()
        self.HOST = host or self.HOST
        self.price, self.open, self.tx, self.trades, self.night = {s.replace("/", "_"): D("1.10000") for s in FX}, True, {}, {}, D("-0.05")

    def known(self, h):
        return h.get("Authorization") == "Bearer " + "t" * 30

    def answer(self, method, path, q, b, fault):
        if path == "/v3/accounts":
            return {"accounts": [{"id": "001-001-1-009", "tags": ["MT4"]}, {"id": "001-001-1-001", "tags": []}]}
        if path.startswith("/v3/instruments/"):
            size = timedelta(days=1) if q["granularity"] == "D" else timedelta(hours=1)
            return {"candles": [{"complete": i < 299, "time": f"{self.clock() - size * (300 - i):%Y-%m-%dT%H:%M:%S}.000000000Z", "mid": {"h": str(1 + i / 3000 + .001), "l": str(1 + i / 3000 - .001), "c": str(1 + i / 3000)}} for i in range(300)]}
        assert path.startswith(self.ACC)
        path = path[len(self.ACC):]
        if path == "/summary":
            v = sum((abs(n) * self.price[s] for s, n in self.held.items()), D(0))
            return {"account": {"currency": "USD", "openTradeCount": sum(1 for n in self.held.values() if n), "NAV": self.usd, "marginAvailable": self.usd - v / 50, "positionValue": v}}
        if path == "/openPositions":
            return {"positions": [{"instrument": s, "long": {"units": max(n, 0)}, "short": {"units": min(n, 0)}} for s, n in self.held.items() if n]}
        if path == "/instruments":
            return {"instruments": [{"name": s, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "displayPrecision": 5} for s in q["instruments"].split(",")]}
        if path == "/pricing":
            return {"prices": [{"instrument": s, "tradeable": self.open, "bids": [{"price": self.price[s] - D("0.00005")}], "asks": [{"price": self.price[s] + D("0.00005")}]} for s in q["instruments"].split(",")]}
        if path == "/orders":
            return self.order(b["order"], fault)
        if path.startswith("/transactions/"):
            return {"transaction": self.tx[path.split("/")[-1]]}
        if path.startswith("/trades/"):
            return {"trade": {"financing": self.trades[path.split("/")[-1]]}}
        i = path.split("@")[1].split("/")[0]
        if i not in self.orders:
            raise Broken(404, {"errorMessage": "The order ID specified does not exist", "errorCode": "NO_SUCH_ORDER"})
        o = self.orders[i]
        if path.endswith("/cancel"):
            if o["state"] != "PENDING":
                raise Broken(404, {"errorMessage": "The order ID specified does not exist"})
            o["state"] = "CANCELLED"
        return {"order": o}

    def order(self, o, fault):
        i, n, s = o["clientExtensions"]["id"], D(o["units"]), o["instrument"]
        assert i not in self.orders and n == int(n) and n
        if fault == "refuse":
            raise Broken(400, {"orderRejectTransaction": {"rejectReason": "INSUFFICIENT_MARGIN"}, "errorMessage": "no"})
        self.orders[i] = o | {"state": "PENDING"}
        if n < 0:
            assert o["positionFill"] == "REDUCE_ONLY" and self.held.get(s, 0) >= -n, "never short"
        if o["type"] == "STOP":
            assert o["timeInForce"] == "GTC" and D(o["priceBound"]) < D(o["price"]) < self.price[s]
            return {"orderCreateTransaction": {}}
        p = self.price[s] + (D("0.00005") if n > 0 else -D("0.00005"))
        if n > 0 and p > D(o["priceBound"]):
            self.orders[i]["state"] = "CANCELLED"
            return {"orderCreateTransaction": {}, "orderCancelTransaction": {"reason": "BOUNDS_VIOLATION"}}
        return {"orderCreateTransaction": {}, "orderFillTransaction": self.fill(i, p)}

    def fill(self, i, p):
        o, k = self.orders[i], str(len(self.tx) + 10)
        n, s = D(o["units"]), o["instrument"]
        self.held[s] = self.held.get(s, D(0)) + n
        self.trades[k] = self.night
        self.usd += self.night if n < 0 else 0
        t = self.tx[k] = {"units": str(n), "price": str(p), "commission": "0.0000", "financing": "0.0000", **({"tradesClosed": [{"tradeID": k}]} if n < 0 else {})}
        o |= {"state": "FILLED", "fillingTransactionID": k}
        return t

    def stops(self):
        return [i for i, o in self.orders.items() if o["type"] == "STOP" and o["state"] == "PENDING"]

    def trigger(self):
        i = self.stops()[0]
        self.fill(i, self.price[self.orders[i]["instrument"]])


class FakeAlpaca(Fake):
    HOST = "https://paper-api.alpaca.markets/v2/"
    slow = False                # limit orders stay open

    def known(self, h):
        return h.get("APCA-API-KEY-ID") == "PK" + "K" * 18

    def answer(self, method, path, q, b, fault):
        path = path[3:]
        if path.startswith("/assets/"):
            return {"tradable": True, "fractionable": path != "/assets/HON"}
        if path == "/account":
            return {"status": "ACTIVE", "trading_blocked": False, "account_blocked": False, "cash": self.usd, "buying_power": self.usd * 4}
        if path == "/positions":
            return [{"symbol": s, "qty": n} for s, n in self.held.items() if n]
        if path == "/orders:by_client_order_id":
            if q["client_order_id"] not in self.orders:
                raise Broken(404, {"code": 40410000, "message": "order not found"})
            return self.orders[q["client_order_id"]]
        if method == "DELETE":
            o = next(o for o in self.orders.values() if o["id"] == path.split("/")[-1])
            if o["status"] != "new":
                raise Broken(422, {"message": "order is not cancelable"})
            o["status"] = "canceled"
            return {}
        assert path == "/orders" and method == "POST"
        if fault == "refuse":
            raise Broken(403, {"code": 40310000, "message": "insufficient buying power"})
        n, s = D(b["qty"]), b["symbol"]
        tied = sum((D(o["qty"]) for o in self.orders.values() if o["symbol"] == s and o["side"] == "sell" and o["status"] == "new"), D(0))
        assert b["client_order_id"] not in self.orders and (n == int(n) or b["time_in_force"] == "day")
        assert b["side"] == "buy" or self.held.get(s, 0) - tied >= n, "never short"
        o = self.orders[b["client_order_id"]] = {**b, "id": f"id{len(self.orders)}", "status": "new", "filled_qty": "0", "filled_avg_price": None}
        if b["type"] == "market" or (b["type"] == "limit" and not self.slow and self.price[s] <= D(b["limit_price"])):
            self.fill(o)
        return o

    def fill(self, o):
        n = D(o["qty"])
        self.held[o["symbol"]] = self.held.get(o["symbol"], D(0)) + (n if o["side"] == "buy" else -n)
        self.usd += -n * self.price[o["symbol"]] * (1 if o["side"] == "buy" else -1)
        o |= {"status": "filled", "filled_qty": o["qty"], "filled_avg_price": str(self.price[o["symbol"]])}

    def stops(self):
        return [i for i, o in self.orders.items() if o["type"] == "stop" and o["status"] == "new"]

    def trigger(self):
        self.fill(self.orders[self.stops()[0]])


class Two(World):
    """A bot with its practice orders at the simulated platforms."""

    def __init__(self, home, bot="shiftforge"):
        super().__init__(bot)
        self.oanda, self.alpaca, self.home = FakeOanda(), FakeAlpaca(), home / bot
        self.oanda.clock = lambda: self.now
        self.alpaca.price = {s: D(101) for s in self.bot.symbols if kind(s) == "stock"}
        self.f.bars = {s: b for s, b in self.f.bars.items() if kind(s) != "fx"}
        self.open()

    def open(self):
        at = {"now": lambda: self.now.timestamp()}
        have = [P.OandaPractice("t" * 30, "-", send=self.oanda, **at), P.AlpacaPaper("PK" + "K" * 18, "s", send=self.alpaca, **at)]
        ks = {kind(s) for s in self.bot.symbols}
        self.d = live.Demo(self.home, self.bot, self.f, [e for e in have if set(e.kinds) & ks], start=False, clock=lambda: self.t, risk="aggressive")
        self.d.set_paused(False, "")
        self.go(4)

    def go(self, seconds=8):
        got = []
        for _ in range(int(seconds)):
            self.t += 1
            self.now += timedelta(seconds=1)
            for s in self.f.quotes:
                self.f.quotes[s] = X.Quote(self.f.quotes[s].bid, self.f.quotes[s].ask, self.now, kind(s))
            if isinstance(self.d, live.Demo):
                self.d.broker.step()
            got += self.d.tick().closed
        return got

    def own(self, s, i):
        o = self.d.own_pick(s)
        self.d.submit(i, o)
        self.go()
        return o

    def right(self):
        for s in self.bot.symbols:
            x, name = (self.oanda, s.replace("/", "_")) if kind(s) == "fx" else (self.alpaca, s)
            lot = self.d.lot(s)
            assert x.held.get(name, D(0)) == (lot.qty if lot else 0), s


@pytest.fixture
def w(tmp_path):
    w = Two(tmp_path)
    yield w
    w.d.close()


def test_shiftforge_trades_shares_at_alpaca_and_currencies_at_oanda(w):
    a, b = w.own("AAPL", "wick-1"), w.own("EUR/USD", "wick-2")
    assert w.d.held() == ["AAPL", "EUR/USD"] and D(w.oanda.sent[0]["order"]["units"]) == b.qty == int(b.qty) and w.alpaca.sent[0]["qty"] == str(a.qty)
    assert len(w.alpaca.stops()) == len(w.oanda.stops()) == 1 and w.d.guarded("AAPL") and w.d.guarded("EUR/USD") and w.d.mode == "PAPER"
    w.right()
    for n, h in enumerate(w.d.holdings()):
        w.d.submit(f"s{n}", w.d.exit_offer(h))
    done = {c.symbol: c for c in w.go()}
    assert not w.d.held() and not w.alpaca.stops() and not w.oanda.stops()
    assert done["EUR/USD"].fees == D("0.05") and done["AAPL"].fees == 0                      # the interest of the nights belongs to the trade
    w.right()


def test_no_order_at_a_platform_rests_on_the_reference_rates(tmp_path):
    """Until OANDA's own days are there, a currency has none. The daily rates of the European Central Bank never fill in."""
    w = World("nightveil")
    ecb = w.f.bars["EUR/USD"]
    oanda, real = FakeOanda(), FakeOanda.answer
    oanda.clock = lambda: w.now
    oanda.answer = lambda method, path, *a: {"candles": []} if path.endswith("/candles") else real(oanda, method, path, *a)
    w.d = live.Demo(tmp_path, w.bot, w.f, [P.OandaPractice("t" * 30, "-", send=oanda, now=lambda: w.now.timestamp())], start=False, clock=lambda: w.t)
    for _ in range(8):
        w.t += 1
        w.d.broker.step()
    assert w.f.bars["EUR/USD"] is ecb and w.d.side_price("EUR/USD", "BUY") and "EUR/USD" not in w.d.feeds.bars
    assert w.d.study("EUR/USD") is None and not [p for p in w.d.plans() if p.ready]
    with pytest.raises(Refused):
        w.d.own_pick("EUR/USD")
    assert w.d.source("EUR/USD")["name"] == "OANDA practice"
    w.d.close()


def test_each_market_keeps_its_own_rule(w):
    s = w.bot.at("EUR/USD")
    assert (s.rule, s.size, s.above200, s.second) == ("rsi2", "1h", True, "") and w.bot.at("AAPL") is w.bot and w.bot.size == "1d" and w.bot.second == "connors"
    assert len(w.d.ruled("EUR/USD").day[-1]) == 16 and len(w.d.ruled("AAPL").day[-1]) == 10 and len(w.d.feeds.bars["EUR/USD"].day[-1]) == 10
    assert "2 hour RSI" in w.d.study("EUR/USD")[0].text and "2 day RSI" in w.d.study("AAPL")[0].text
    c = np.r_[np.linspace(1, 1.2, 298), 1.19, 1.17]
    b = rules.Bars([f"{w.now - timedelta(hours=300 - i):%Y-%m-%dT%H:00}" for i in range(300)], c + .001, c - .001, c)
    w.d.broker.at("EUR/USD").hours["EUR/USD"] = b
    word, why = w.d.advice("EUR/USD")
    assert (word, why) == ("BUY NOW", "Short, sharp dip")
    w.d.submit("wick-1", w.d.offer(next(p for p in w.d.plans() if p.ready)))
    w.go()
    assert w.d.held() == ["EUR/USD"] and w.d.block("GBP/USD") == ""
    w.now += timedelta(hours=1)
    c = np.r_[c, 1.21]
    w.d.broker.at("EUR/USD").hours["EUR/USD"] = rules.Bars([*b.day, f"{w.now - timedelta(minutes=5):%Y-%m-%dT%H:00}"], c + .001, c - .001, c)
    for q in w.d.broker.parts:
        q._due = {k: 1e9 if k.startswith("bars") else v for k, v in q._due.items()}
    assert len(w.go()) == 1 and w.d.finished()[0]["reason"] == "The price bounced back"
    w.now += timedelta(hours=5)
    w.go(4)
    assert w.d.block("GBP/USD") == "The last finished hour is missing"


@pytest.mark.parametrize("s", ["AAPL", "GBP/USD"])
def test_stops_rest_there_and_work_while_the_computer_is_off(w, s):
    x = w.alpaca if s == "AAPL" else w.oanda
    w.own(s, "wick-1")
    w.d.close()
    x.price[s.replace("/", "_")] *= D("0.9")
    x.trigger()
    w.now += timedelta(minutes=30)
    w.open()
    w.go(6)
    assert not w.d.held() and w.d.finished()[0]["reason"] == "Protective stop" and D(w.d.finished()[0]["net"]) < 0
    w.right()


@pytest.mark.parametrize("s", ["AAPL", "GBP/USD"])
@pytest.mark.parametrize("fault,state", [("lost_reply", "FILLED"), ("lost_request", "EXPIRED"), ("refuse", "REJECTED")])
def test_lost_answers_and_refusals(w, s, fault, state):
    x = w.alpaca if s == "AAPL" else w.oanda
    x.fault = fault
    w.own(s, "wick-1")
    w.go(70)
    assert w.d.find("wick-1").state == state and w.d.reconcile() and len([1 for o in x.sent if "wick-1" in json.dumps(o)]) == 1
    if state == "REJECTED":
        assert "nsufficient" in w.d.find("wick-1").reason
    w.right()


def test_a_purchase_that_alpaca_does_not_fill_is_taken_back(w):
    w.alpaca.slow = True
    w.own("MSFT", "wick-1")
    w.go(40)
    assert w.d.find("wick-1").state == "EXPIRED" and not w.d.held() and all(o["status"] == "canceled" for o in w.alpaca.orders.values())
    w.alpaca.slow = False
    w.go(300)
    w.own("MSFT", "wick-2")
    w.right()


def test_a_price_that_ran_away_and_a_closed_market(w):
    o = w.d.own_pick("EUR/USD")
    w.oanda.price["EUR_USD"] = D("1.2")
    w.d.submit("wick-1", o)
    w.go()
    assert w.d.find("wick-1").state == "EXPIRED" and w.d.find("wick-1").reason == "The price moved too far"
    w.oanda.open = False
    w.go(70)
    assert w.d.advice("GBP/USD") == ("WAIT", "The currency market is closed")


def test_wick_stays_away_from_trades_of_others(w):
    """At OANDA all orders in a pair are one position, so a second program or the owner would get in the way."""
    w.oanda.held["EUR_USD"] = D(500)
    w.go(20)
    assert "outside Wick" in w.d.block("EUR/USD") and not w.d.block("GBP/USD")
    w.own("GBP/USD", "wick-1")
    w.oanda.held["GBP_USD"] = D(0)
    w.oanda.orders[w.oanda.stops()[0]]["state"] = "CANCELLED"
    n = len(w.oanda.sent)
    w.go(30)
    assert w.d.missing("GBP/USD") and len(w.oanda.sent) <= n + 1
    w.d.settle("GBP/USD")
    assert not w.d.held()


def test_wick_takes_an_account_without_trades_and_stays_there():
    asked = []

    def send(m, u, h, b=None):
        asked.append(u)
        if u.endswith("/accounts"):
            return 200, json.dumps({"accounts": [{"id": f"001-{i}"} for i in range(4)]}).encode()
        i = int(u.split("001-")[1][0])
        return 200, json.dumps({"account": {"currency": "EUR" if i == 0 else "USD", "openTradeCount": 2 if i == 1 else 0}}).encode()
    e = P.OandaPractice("t", "", send=send)
    assert e._acc == "/accounts/001-2" and e._secret == "001-2" and len(asked) == 5
    assert P.OandaPractice("t", "001-2", send=None)._acc == "/accounts/001-2"


def test_nothing_is_borrowed():
    f = FakeOanda()
    f.usd, f.held = D(1000), {"EUR_USD": D(700)}
    a = P.OandaPractice("t" * 30, "-", send=f).account()
    assert a.free["USD"] == D(1000) - 700 * D("1.1") and a.total == {"EUR/USD": 700}


def test_markets_without_a_platform_stay_with_the_simulated_broker(tmp_path):
    w = Two(tmp_path, "tux")
    w.own("BTC/USD", "wick-1")
    w.own("SPY", "wick-2")
    assert w.d.held() == ["BTC/USD", "SPY"] and len(w.alpaca.sent) == 2 and w.d.rate("BTC/USD") == D("0.0025") and w.d.rate("SPY") == 0
    w.d.close()
    w.open()
    assert w.d.held() == ["BTC/USD", "SPY"] and len(w.d.db.execute("SELECT * FROM entries").fetchall()) == 4          # money, two purchases, one fee
    w.d.close()


def test_practice_and_real_money_can_not_be_mixed_up(tmp_path):
    b = BOTS["nightveil"]
    w = World(b)
    real, pretend = P.Oanda("t" * 30, "-", send=FakeOanda()), P.OandaPractice("t" * 30, "-", send=FakeOanda())
    a = live.Activation.make(live.Limits.read(OK), True, w.now, 720)
    with pytest.raises(LiveRefused):
        live.Demo(tmp_path / "a", b, w.f, [real], start=False)
    with pytest.raises(LiveRefused, match="first small trade"):
        live.Live(tmp_path / "b", b, w.f, [real], a, start=False)
    d = live.Demo(tmp_path / "c", b, w.f, [pretend], start=False)
    d.mode = "LIVE"
    with pytest.raises(LiveRefused):
        Bridge(w.d, lambda m: None).use(d)
    d.close()
    pretend.url = P.Oanda.url
    assert not P.is_practice(X.LiveBroker(":memory:", pretend, FX, live.allow, start=False))
    assert "https://api.alpaca.markets" not in __import__("inspect").getsource(P)


def test_the_first_real_trade_at_oanda_is_one_euro(tmp_path):
    f = FakeOanda("https://api-fxtrade.oanda.com/v3/")
    f.usd, f.night = D(5), D(0)
    from datetime import datetime, timezone
    f.clock = lambda: datetime.now(timezone.utc)
    f.open = False
    t = live.FirstTrade(tmp_path / "oanda", P.Oanda("t" * 30, "-", send=f), wait=lambda s: None, start=False)
    t.run()
    assert not t.good and "closed now" in t.lines[-1] and not f.sent
    f.open = True
    t = live.FirstTrade(tmp_path / "oanda", P.Oanda("t" * 30, "-", send=f), wait=lambda s: None, start=False)
    t.run()
    assert t.good and live.proven(tmp_path, "oanda") and [o["order"]["units"] for o in f.sent] == ["1", "-1", "-1"] and not f.stops() and f.held["EUR_USD"] == 0


def test_connecting_in_the_window(tmp_path, monkeypatch):
    kept, o, al = {}, FakeOanda(), FakeAlpaca()
    monkeypatch.setattr(keys, "_store", lambda: type("K", (), {"set_password": lambda s, n, k, v: kept.__setitem__(k, v), "get_password": lambda s, n, k: kept.get(k), "delete_password": lambda s, n, k: kept.pop(k)})())
    w = World("shiftforge")
    o.clock, al.price = (lambda: w.now), {s: D(101) for s in w.bot.symbols if kind(s) == "stock"}
    a = appmod.App(Settings(model="shiftforge"), tmp_path, feeds=w.f, log=lambda s: None, threads=False,
                   make=lambda x, k, s: P.PLATFORMS[x](k, s, send={"oanda-practice": o, "alpaca-practice": al, "oanda": FakeOanda("https://api-fxtrade.oanda.com/v3/")}[x], now=lambda: w.now.timestamp()))

    def go(**m):
        m = {"action": "connect", **m}
        a.ask_platform(m)
        return a.do(m)
    fx = next(m for m in a.state()["markets"] if m["symbol"] == "EUR/USD")
    assert "Connect your OANDA" in fx["advice"]["why"] and a.state()["live"]["kinds"] == ["stock", "fx"]
    with pytest.raises(ValueError):
        go(platform="oanda-practice")
    with pytest.raises(Refused, match="own"):
        go(platform="oanda-practice", key="x" * 30)
    with pytest.raises(ValueError, match="PK"):
        go(platform="alpaca-practice", key="AK" + "K" * 18, secret="s" * 30)
    assert "100000.00 USD" in go(platform="oanda-practice", key="t" * 30) and "connected" in go(platform="alpaca-practice", key="PK" + "K" * 18, secret="s" * 30)
    assert a.bridge.desk is a.demo and [p.exchange.key for p in a.demo.broker.parts] == ["oanda-practice", "alpaca-practice"]
    for _ in range(4):
        w.now += timedelta(seconds=5)
        for p in a.demo.broker.parts:
            p._due = {}
            p.step()
        a.demo._next = 0
        a.step()
    s = a.state()
    on = {p["key"]: p for p in s["live"]["platforms"]}
    assert s["account"] == "practice" and "practice account" in s["account_note"] and on["oanda-practice"]["free"] == "100000.00" and not on["oanda"]["on"] and "t" * 30 not in json.dumps(s, default=str)
    a.do({"action": "bot", "key": "nightveil"})
    assert a.bridge.desk is a.demo and len(a.demo.broker.parts) == 1
    a.do({"action": "bot", "key": "drake"})
    assert a.demo is None and a.bridge.desk is a.practice
    a.do({"action": "bot", "key": "shiftforge"})
    a.do({"action": "disconnect", "platform": "oanda-practice"})
    assert list(kept) == ["alpaca-practice"] and len(a.demo.broker.parts) == 1 and a.settings.v["demo"] == {"stock": "alpaca-practice"}
    go(platform="oanda", key="t" * 30)
    with pytest.raises(Refused, match="first small trade"):
        a.do({"action": "live_start", "yes": True, **OK})
    assert a.live is None and CRYPTO
    a.close()

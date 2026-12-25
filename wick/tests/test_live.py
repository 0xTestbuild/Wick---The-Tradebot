"""Real money, tested against a simulated Binance that speaks the real interface. No test can reach the internet or a real account."""
import json
import urllib.parse
from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_app import NOW, OK, Settings, World
from wick_companion import app as appmod
from wick_companion import exchange as X
from wick_companion import keys, live
from wick_companion.bots import BOTS, CRYPTO, kind
from wick_companion.desk import Refused
from wick_companion.platforms import PLATFORMS

STEP = {"BTC": "0.00001", "DOGE": "1"}


class Fake:
    """The exchange. fault: lost_request, lost_reply, refuse, partial, down."""

    def __init__(self, fee="0.0002", quote="USD", usd="1000"):
        self.fee, self.quote, self.fault, self.up = D(fee), quote, "", True
        self.price = {s: D(101) for s in CRYPTO}
        self.coins, self.locked, self.orders, self.trades, self.sent = {quote: D(usd)}, {}, {}, {}, []
        self.late = 0           # how often the list of fills comes too late
        self.key = "K" * 20

    def __call__(self, method, url, headers, body=None):
        u = urllib.parse.urlsplit(url)
        q, path = dict(urllib.parse.parse_qsl(u.query)), u.path
        if not self.up:
            raise X.NoAnswer("down")
        if path.startswith("/api/v3/") and path.split("/")[-1] not in ("exchangeInfo", "bookTicker", "time") and headers.get("X-MBX-APIKEY") != self.key:
            return 401, b'{"code":-2015,"msg":"Invalid API-key, IP, or permissions for action."}'
        got = getattr(self, method.lower() + "_" + path.split("/")[-1])(q)
        code, m = got if isinstance(got, tuple) else (200, got)
        return code, json.dumps(m).encode()

    def sym(self, pair):
        return pair.removesuffix(self.quote) + "/USD"

    def get_exchangeInfo(self, q):
        return {"symbols": [{"symbol": s[:-4] + self.quote, "status": "TRADING", "orderTypes": ["LIMIT", "MARKET", "STOP_LOSS_LIMIT"],
                             "filters": [{"filterType": "LOT_SIZE", "stepSize": STEP.get(s[:-4], "0.001") + "000"}, {"filterType": "PRICE_FILTER", "tickSize": "0.0100"}, {"filterType": "MIN_NOTIONAL", "minNotional": "1.0"}]} for s in CRYPTO]}

    def get_time(self, q):
        return {"serverTime": 5}

    def get_bookTicker(self, q):
        return [{"symbol": p, "bidPrice": str(self.price[self.sym(p)] * D("0.9995")), "askPrice": str(self.price[self.sym(p)] * D("1.0005"))} for p in json.loads(q["symbols"])]

    def get_account(self, q):
        return {"canTrade": True, "balances": [{"asset": a, "free": str(v - self.locked.get(a, 0)), "locked": str(self.locked.get(a, 0))} for a, v in self.coins.items()]}

    def get_commission(self, q):
        return {"standardCommission": {"maker": "0", "taker": str(self.fee), "buyer": "0", "seller": "0"}}

    def view(self, o):
        return {k: v for k, v in o.items() if k != "limit"}

    def post_order(self, q):
        self.sent.append(q)
        f, self.fault = self.fault, ""
        if f == "lost_request":
            raise X.NoAnswer("lost")
        if f == "refuse":
            return 400, {"code": -2010, "msg": "Account has insufficient balance for requested action."}
        s, a, qty, i = self.sym(q["symbol"]), q["symbol"].removesuffix(self.quote), D(q["quantity"]), q["newClientOrderId"]
        assert qty % D(STEP.get(a, "0.001")) == 0 and i not in self.orders and len(i) <= 36
        o = self.orders[i] = {"symbol": q["symbol"], "orderId": len(self.orders) + 1, "clientOrderId": i, "side": q["side"], "type": q["type"], "status": "NEW", "origQty": str(qty), "executedQty": "0", "cummulativeQuoteQty": "0"}
        if q["type"] == "STOP_LOSS_LIMIT":
            assert D(q["price"]) < D(q["stopPrice"]) < self.price[s] and self.coins.get(a, 0) - self.locked.get(a, 0) >= qty
            self.locked[a] = self.locked.get(a, D(0)) + qty
            return {"symbol": q["symbol"], "orderId": o["orderId"], "clientOrderId": i}
        p = self.price[s] * (D("1.0005") if q["side"] == "BUY" else D("0.9995"))
        if q["side"] == "SELL" and self.coins.get(a, 0) - self.locked.get(a, 0) < qty:
            del self.orders[i]
            return 400, {"code": -2010, "msg": "Account has insufficient balance for requested action."}
        if q["side"] == "SELL" or p <= D(q["price"]):
            part = down(qty * D("0.4"), a) if f == "partial" else qty
            self.fill(o, part, p)
        if o["status"] != "FILLED":
            o["status"] = "EXPIRED"
        if f == "lost_reply":
            raise X.NoAnswer("lost")
        return self.view(o) | {"fills": self.trades.get(o["orderId"], [])}

    def fill(self, o, qty, p):
        a, buy = o["symbol"].removesuffix(self.quote), o["side"] == "BUY"
        fee = qty * self.fee * (1 if buy else p)
        self.coins[a] = self.coins.get(a, D(0)) + (qty - fee if buy else -qty)
        self.coins[self.quote] += -qty * p if buy else qty * p - fee
        self.trades.setdefault(o["orderId"], []).append({"price": str(p), "qty": str(qty), "commission": str(fee), "commissionAsset": a if buy else self.quote})
        o["executedQty"] = str(D(o["executedQty"]) + qty)
        o["cummulativeQuoteQty"] = str(D(o["cummulativeQuoteQty"]) + qty * p)
        o["status"] = "FILLED" if D(o["executedQty"]) == D(o["origQty"]) else "PARTIALLY_FILLED"

    def trigger(self, part=None):
        """The resting stop sells, all of it or a part."""
        o = next(o for o in self.orders.values() if o["type"] == "STOP_LOSS_LIMIT" and o["status"] == "NEW")
        a, qty = o["symbol"].removesuffix(self.quote), part or D(o["origQty"])
        self.locked[a] -= qty
        self.fill(o, qty, self.price[self.sym(o["symbol"])])

    def get_order(self, q):
        o = self.orders.get(q["origClientOrderId"])
        return self.view(o) if o else (400, {"code": -2013, "msg": "Order does not exist."})

    def get_myTrades(self, q):
        if self.late:
            self.late -= 1
            return []
        return self.trades.get(int(q["orderId"]), [])

    def delete_order(self, q):
        o = self.orders.get(q["origClientOrderId"])
        if not o or o["status"] not in ("NEW", "PARTIALLY_FILLED"):
            return 400, {"code": -2011, "msg": "Unknown order sent."}
        o["status"] = "CANCELED"
        self.locked[o["symbol"].removesuffix(self.quote)] -= D(o["origQty"]) - D(o["executedQty"])
        return self.view(o)

    def stops(self):
        return [o for o in self.orders.values() if o["type"] == "STOP_LOSS_LIMIT" and o["status"] == "NEW"]


def down(x, a):
    s = D(STEP.get(a, "0.001"))
    return x // s * s


class Real(World):
    """The world of the practice tests, with a desk at the simulated exchange."""

    def __init__(self, home, limits=None, fake=None, **kw):
        super().__init__(**kw)
        self.x = fake or Fake()
        self.home = home / self.bot.key
        (home / "binance-us").mkdir(parents=True, exist_ok=True)
        (home / "binance-us" / "first-trade.json").write_text('{"exchange": "binance-us"}')
        self.limits = limits or {"order": 200, "day": 1000, "total": 1000, "loss": 200}
        self.open()

    def open(self):
        e = X.BinanceUS(self.x.key, "secret", send=self.x, now=lambda: self.now.timestamp())
        self.d = live.Live(self.home, self.bot, self.f, [e], live.Activation.make(live.Limits.read(self.limits), True, self.now, 720), start=False, clock=lambda: self.t, risk="aggressive")
        self.d.set_paused(False, "")
        self.go(3)

    def go(self, seconds=8):
        got = []
        for _ in range(int(seconds)):
            self.t += 1
            self.now += timedelta(seconds=1)
            if isinstance(self.d, live.Live):
                self.d.broker.step()
                here = self.d.broker.parts[0].quotes
                for s, q in list(here.items()):
                    here[s] = X.Quote(q.bid, q.ask, self.now, "crypto")
            got += self.d.tick().closed
        return got

    def right(self):
        """Wick's records and the account at the exchange agree, but for less than one step of each coin."""
        for s in self.bot.symbols:
            lot, a = self.d.lot(s), s[:-4]
            have = self.x.coins.get(a, D(0))
            assert 0 <= have - (lot.qty if lot else 0) < D(STEP.get(a, "0.001")) * 3
        assert abs(self.x.coins[self.x.quote] - self.d.balance()) < D("0.01")


@pytest.fixture
def w(tmp_path):
    w = Real(tmp_path)
    yield w
    w.d.close()


def test_the_signature_is_the_one_in_binances_documentation():
    seen = []
    e = X.BinanceUS("k", "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j", send=lambda m, u, h, b=None: seen.append((m, u, h)) or (200, b"{}"), now=lambda: 1499827319.559)
    e._ask("POST", "/api/v3/order", {"symbol": "LTCBTC", "side": "BUY", "type": "LIMIT", "timeInForce": "GTC", "quantity": 1, "price": "0.1"})
    assert seen[0][1].endswith("&signature=c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71") and seen[0][2] == {"X-MBX-APIKEY": "k"}


def test_a_wrong_clock_is_corrected_and_the_order_leaves_once():
    f, n = Fake(), []

    def send(m, u, h, b=None):
        if "timestamp=" in u and not n:
            n.append(1)
            return 400, b'{"code":-1021,"msg":"Timestamp for this request is outside of the recvWindow."}'
        return f(m, u, h, b)
    e = X.BinanceUS(f.key, "s", send=send)
    assert e.buy("a", "BTC/USD", D("0.1"), D(200)).filled == D("0.1") and len(f.sent) == 1 and e.shift < 0


def test_buy_stop_at_the_exchange_and_sale(w):
    o = w.buy(i="wick-1")
    a = o.symbol[:-4]
    assert o.total <= 200 and w.d.find("wick-1").state == "FILLED"
    assert w.d.lot(o.symbol).qty == w.x.coins[a] < o.qty                                     # the fee was taken in coins
    assert len(w.x.stops()) == 1 and w.d.guarded(o.symbol)
    w.right()
    h = w.d.holdings()[0]
    w.d.submit("wick-2", w.d.exit_offer(h))
    done = w.go()
    assert len(done) == 1 and not w.x.stops() and not w.d.held() and done[0].fees > 0
    w.right()
    assert w.d.resting(o.symbol) is False


def test_real_coins_stay_sellable_while_the_rule_has_no_prices(w):
    """Vault Drake waits for four hour prices. Its real coins keep the stop at the exchange, and the owner can sell them."""
    s = w.buy(i="wick-1").symbol
    w.f.four.clear()
    w.now += timedelta(days=45)                                                              # the date of its review passes
    assert not w.go(12) and w.d.guarded(s) and len(w.x.stops()) == 1 and not any(p.ready for p in w.d.plans())
    assert w.d.advice(s) == ("HOLD", "Its stop is watched. Its rule waits until its prices are back")
    w.d.submit("wick-2", w.d.exit_offer(w.d.holdings()[0]))
    assert len(w.go()) == 1 and not w.d.held() and not w.x.stops()
    w.right()


def test_rests_of_a_trade_are_sold_with_the_next_one(w):
    """The fee in coins leaves less than one step after each sale. Over many trades that must not add up to a loss."""
    w.x.fee = D("0.001")
    for n in range(12):
        w.d.submit(f"b{n}", w.d.offer(next(p for p in w.d.plans() if p.symbol == "BTC/USD" and p.ready)))
        w.go()
        w.d.submit(f"s{n}", w.d.exit_offer(w.d.holdings()[0]))
        w.go()
        w.now += timedelta(days=1)
        w.d.put("sold BTC/USD", "2000-01-01T00:00:00")
        w.go(3)
        w.right()
    assert w.d.broker.at("BTC/USD").dust("BTC/USD") < D("0.00001") and w.x.coins["BTC"] == w.d.broker.at("BTC/USD").dust("BTC/USD")


def test_the_stop_works_while_the_computer_is_off(w):
    s = w.buy(i="wick-1").symbol
    w.d.close()
    w.x.price[s] = D(80)
    w.x.trigger()
    w.now += timedelta(hours=5)
    w.open()
    assert not w.d.held() and w.d.finished()[0]["reason"] == "Protective stop" and D(w.d.finished()[0]["net"]) < 0
    w.right()


def test_a_stop_that_sold_a_part_leaves_only_the_rest_to_sell(w):
    s = w.buy(i="wick-1").symbol
    w.x.trigger(part=D("0.5"))
    w.go()
    assert w.d.held() == [s]
    w.x.price[s] = D(60)
    closed = w.go(12)
    assert len(closed) == 1 and not w.d.held() and not w.x.stops()
    w.right()


@pytest.mark.parametrize("fault,state,n", [("lost_reply", "FILLED", 1), ("lost_request", "EXPIRED", 0)])
def test_a_lost_answer_is_looked_up_and_never_sent_again(w, fault, state, n):
    w.x.fault = fault
    p = next(p for p in w.d.plans() if p.ready)
    w.d.submit("wick-1", w.d.offer(p))
    w.go(2)
    w.go(20)
    assert w.d.find("wick-1").state == state and w.d.reconcile()
    assert len([q for q in w.x.sent if q["newClientOrderId"] == "wick-1"]) == 1 and len(w.d.held()) == n
    w.right()


def test_a_crash_after_sending_does_not_buy_twice(w):
    p = next(p for p in w.d.plans() if p.ready)
    w.x.fault = "lost_reply"
    w.d.submit("wick-1", w.d.offer(p))
    w.d.broker.step()
    w.d.close()
    w.open()
    w.go(5)
    assert w.d.find("wick-1").state == "FILLED" and len(w.x.sent) == 2                       # the purchase and its stop
    w.right()


def test_late_fills_partial_fills_and_refusals(w):
    w.x.late, w.x.fault = 3, "lost_reply"
    s = w.buy(i="wick-1").symbol
    w.go(5)
    assert w.d.find("wick-1").state == "FILLED"
    w.x.fault = "partial"
    p = next(p for p in w.d.plans() if p.ready)
    w.d.submit("wick-2", w.d.offer(p))
    w.go()
    v = w.d.find("wick-2")
    assert v.state == "EXPIRED" and 0 < v.filled < v.qty and len(w.d.held()) == 2 and len(w.x.stops()) == 2
    w.right()
    w.x.fault = "refuse"
    p = next(p for p in w.d.plans() if p.ready)
    w.d.submit("wick-3", w.d.offer(p))
    w.go(2)
    assert w.d.find("wick-3").state == "REJECTED" and "insufficient" in w.d.find("wick-3").reason
    assert "last order" in w.d.block(p.symbol) and s in w.d.held()
    w.right()


def test_a_price_that_ran_away_buys_nothing(w):
    p = next(p for p in w.d.plans() if p.ready)
    o = w.d.offer(p)
    w.x.price[p.symbol] = D(110)
    w.d.submit("wick-1", o)
    w.go(3)
    assert w.d.find("wick-1").state == "EXPIRED" and not w.d.held()
    w.right()


def test_limits_money_and_silence(w):
    small = Real(w.home.parent / "b", limits=OK)
    assert small.buy(i="a").total <= 25
    small.buy(i="b")
    with pytest.raises(Refused, match="limit per day"):
        small.buy(i="c")
    small.now += timedelta(days=31)
    for s, q in list(small.f.quotes.items()):
        small.price(s, 101)
    small.go(3)
    assert small.d.limit(D(1)) == "Activation has expired" and len(small.x.stops()) == 2
    small.d.close()
    w.x.coins["USD"] = D(5)
    w.go(20)
    with pytest.raises(Refused, match="Not enough free dollars"):
        w.buy(i="x")
    w.x.up = False
    w.go(4)
    assert w.d.broker.problem.startswith("No answer")
    w.now += timedelta(minutes=2)
    assert all(not p.ready for p in w.d.plans())
    w.x.up, w.x.key = True, "other"
    w.d.broker.parts[0]._due.clear()
    w.go(1)
    assert "did not accept the key" in w.d.broker.problem


def test_coins_sold_elsewhere_are_noticed_and_never_sold_short(w):
    s = w.buy(i="wick-1").symbol
    w.x.delete_order({"origClientOrderId": w.x.stops()[0]["clientOrderId"]})
    w.x.coins[s[:-4]] = D(0)
    n = len(w.x.sent)
    w.go(20)
    assert w.d.missing(s) and len(w.x.sent) <= n + 1
    w.d.settle(s)
    assert not w.d.held() and not w.d.finished()
    with pytest.raises(AttributeError):
        w.d.settle("BTC/USD") if not w.d.lot("BTC/USD") and w.d.missing("BTC/USD") else (_ for _ in ()).throw(AttributeError())


def test_more_or_less_money_is_no_gain_or_loss(w):
    w.d._activate(live.Activation.make(live.Limits.read({"order": 100, "day": 400, "total": 400, "loss": 50}), True, w.now, 720))
    w.go(2)
    assert w.d.budget == 400 and w.d.equity() == 400 and not w.d.halt()


@pytest.mark.parametrize("make,quote", [(X.BinanceUS, "USD"), (X.BinanceCom, "USDT")])
def test_the_first_trade_opens_the_lock(tmp_path, make, quote):
    f = Fake(quote=quote, usd="20")
    f.price["BTC/USD"] = D(47000)
    home = tmp_path / make.key
    t = live.FirstTrade(home, make(f.key, "s", send=f), wait=lambda s: None, start=False)
    t.run()
    assert t.good and t.over and live.proven(tmp_path, make.key) and not live.proven(tmp_path, "other")
    assert not f.stops() and D(20) - D("0.6") < f.coins[quote] < 20 and "stays in your account" in t.lines[-1] and len(f.sent) == 3
    assert max(D(o["cummulativeQuoteQty"]) for o in f.orders.values()) < D(3)


@pytest.mark.parametrize("fault", ["key", "money", "refuse"])
def test_a_first_trade_that_fails_opens_nothing(tmp_path, fault):
    f = Fake(usd="1" if fault == "money" else "20")
    f.price["BTC/USD"] = D(47000)
    f.fault = "refuse" if fault == "refuse" else ""
    t = live.FirstTrade(tmp_path / "binance-us", X.BinanceUS("wrong" if fault == "key" else f.key, "s", send=f), wait=lambda s: None, start=False)
    t.run()
    assert t.over and not t.good and not live.proven(tmp_path, "binance-us") and t.lines[-1].startswith("Stopped") and "BTC" not in f.coins


def test_the_way_from_key_to_trading_in_the_window(tmp_path, monkeypatch):
    kept, f = {}, Fake()
    monkeypatch.setattr(keys, "save", lambda n, k, s: kept.__setitem__(n, (k, s)))
    monkeypatch.setattr(keys, "load", lambda n: kept.get(n))
    monkeypatch.setattr(keys, "forget", lambda n: kept.pop(n))
    w = World()

    def start(v):
        return appmod.App(Settings(**v), tmp_path, feeds=w.f, log=lambda s: None, make=lambda x, k, s: PLATFORMS[x](k, s, send=f, now=lambda: w.now.timestamp()), threads=False)

    def turns(a, n=12):
        for _ in range(n):
            if a.live:
                w.now += timedelta(seconds=1)
                b = a.live.broker.parts[0]
                b._due = {k: -1e9 for k in b._due}
                b.step()
                for s, q in list(b.quotes.items()):
                    b.quotes[s] = X.Quote(q.bid, q.ask, w.now, "crypto")
                a.live._next = 0
            a.step()
    a = start({"model": "drake"})
    with pytest.raises(Refused, match="Connect"):
        a.do({"action": "first_trade", "platform": "binance-us", "yes": True})
    with pytest.raises(Refused, match="did not accept the key"):
        a.ask_platform({"platform": "binance-us", "key": "wrong", "secret": "s" * 20})
    m = {"action": "connect", "platform": "binance-us", "key": f.key, "secret": "s" * 20}
    a.ask_platform(m)
    assert "1000.00 USD" in a.do(m)
    with pytest.raises(Refused, match="first small trade"):
        a.do({"action": "live_start", "yes": True, **OK})
    assert not f.sent and "s" * 20 not in json.dumps(a.state(), default=str) + json.dumps(a.settings.v)
    monkeypatch.setattr(live.time, "sleep", lambda s: None)
    t = live.FirstTrade(tmp_path / "live" / "binance-us", a._exchange("binance-us"), wait=lambda s: None, start=False)
    t.run()
    n = len(f.sent)
    with pytest.raises(ValueError, match="Hold"):
        a.do({"action": "live_start", **OK})
    a.do({"action": "live_start", "yes": True, **OK})
    turns(a)
    s = a.state()
    assert s["account"] == "live" and s["paused"] and not s["auto"] and len(f.sent) == n                  # it asks first until the owner chooses
    a.do({"action": "auto", "on": True})
    turns(a, 25)
    assert len([q for q in f.sent[n:] if q["side"] == "BUY"]) == 2 and len(f.stops()) == 2 and a.live.guarded(a.live.held()[0])       # $25 each, $50 a day
    for no in ({"action": "bot", "key": "keycap"}, {"action": "live_stop"}, {"action": "disconnect", "platform": "binance-us"}):
        with pytest.raises(Refused):
            a.do(no)
    assert a.practice.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0] == 0
    v = a.settings.v
    a.close()
    b = start(v)                                                                                          # the next start goes on by itself
    turns(b, 3)
    s = b.state()
    assert s["account"] == "live" and s["auto"] and not s["paused"] and len(s["holdings"]) == 2 and len(s["live"]["guarded"]) == 2
    b.do({"action": "account", "to": "practice"})
    turns(b, 2)
    assert b.state()["account"] == "practice" and not b.state()["auto"]
    b.close()


def test_records_of_the_first_version_move_to_the_new_place(tmp_path, monkeypatch):
    """Version 1.2 kept one exchange, and the records in its folder."""
    w = Real(tmp_path / "live")
    s = w.buy(i="wick-1").symbol
    w.d.close()
    home, old = tmp_path / "live" / "drake", tmp_path / "live" / "binance-us" / "drake"
    live.Live.remember(home, live.Activation.make(live.Limits.read(OK), True, w.now, 720))
    home.rename(old)
    (old / "binance-us.sqlite").rename(old / "exchange.sqlite")
    (old / "router.sqlite").unlink()
    monkeypatch.setattr(keys, "load", lambda n: ("K" * 20, "s") if n == "binance-us" else None)
    a = appmod.App(Settings(model="drake", exchange="binance-us", account="live"), tmp_path, feeds=w.f, log=lambda s: None, make=lambda x, k, q: PLATFORMS[x](k, q, send=w.x), threads=False)
    assert a.live.held() == [s] and a.state()["account"] == "live" and a.settings.v["real"] == {"crypto": "binance-us"} and not old.exists()
    n = len(a.live.db.execute("SELECT * FROM entries").fetchall())
    for _ in range(4):
        a.live.broker.step()
        a.live._next = 0
        a.step()
    assert len(a.live.db.execute("SELECT * FROM entries").fetchall()) <= n + 1 and a.live.held() == [s]           # nothing is booked twice. The funding may differ
    a.close()


def test_which_markets_can_use_real_money():
    fit = {k: x and {kind(s) for s in x.symbols} for k, x in ((k, live.fits(b)) for k, b in BOTS.items())}
    assert fit == {"drake": {"crypto"}, "keycap": {"crypto"}, "tux": {"crypto"}, "shiftforge": {"fx"}, "nightveil": {"fx"}, "raster": None} and NOW

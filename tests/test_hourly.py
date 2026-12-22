"""The hourly practice bot against a simulated OANDA. A pass here says nothing about the real broker."""
import json
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlsplit

import numpy as np
import pytest
import requests
from fakes import reply

from horizonlab.adapters import hourly
from horizonlab.adapters.hourly import HOUR, PAIRS, HourlyRunner
from horizonlab.adapters.lease import LeaseHeld, LeaseStore
from horizonlab.adapters.oanda import Oanda
from horizonlab.adapters.paper import NotReady
from horizonlab.util import D, digest

ACC = "101-001-1-001"
T0 = int(datetime(2026, 3, 2, tzinfo=UTC).timestamp())           # price paths are invented, no gaps for weekends
HALF = 0.00005


class Exchange:
    """Trades, stops and candles of an account. Prices change once an hour."""

    def __init__(self, seed=3, n=900):
        rng = np.random.default_rng(seed)
        self.px = {p: np.round((150 if p == "USD_JPY" else 1.1) * np.exp(np.cumsum(rng.normal(3e-5, 1e-3, n))), 5) for p in PAIRS}      # opening price of each hour
        self.k, self.list, self.tx, self.orders, self.n, self.sent, self.lose, self.closed_market, self.spread = 700, [], {}, [], 10, [], 0, False, HALF

    def now(self):
        return datetime.fromtimestamp(T0 + self.k * HOUR + 360, UTC)

    def quote(self, p):
        m = self.px[p][self.k]
        return D(f"{m * (1 - self.spread):.5f}"), D(f"{m * (1 + self.spread):.5f}")

    def id(self):
        self.n += 1
        return str(self.n)

    def ts(self):
        return self.now().strftime("%Y-%m-%dT%H:%M:%S.123456789Z")

    def end(self, t, price, reason):
        u = D(t["currentUnits"])
        pl = u * (price - D(t["price"]))
        t |= {"state": "CLOSED", "currentUnits": "0", "realizedPL": str(pl / price if t["instrument"].startswith("USD_") else pl), "unrealizedPL": "0", "closeTime": self.ts(), "averageClosePrice": str(price), "closingTransactionIDs": [i := self.id()]}
        self.tx[i] = {"id": i, "type": "ORDER_FILL", "reason": reason, "halfSpreadCost": "0.05"}

    def tick(self, hours=1):
        for _ in range(hours):
            self.k += 1
            for t in self.list:
                if t["state"] == "OPEN":
                    b = self.quote(t["instrument"])[0]
                    if b <= D(t["stopLossOrder"]["price"]):
                        self.end(t, b, "STOP_LOSS_ORDER")
                    else:
                        t["unrealizedPL"] = str(D(t["currentUnits"]) * (b - D(t["price"])) / (b if t["instrument"].startswith("USD_") else 1))

    def send(self, request, **kw):
        u = urlsplit(request.url)
        q, body = dict(parse_qsl(u.query)), json.loads(request.body) if request.body else {}
        code, out = self.answer(request.method, u.path.removeprefix("/v3"), q, body)
        if request.method != "GET":
            self.sent.append((request.method, u.path, body))
            if self.lose:
                self.lose -= 1
                raise requests.ConnectionError("connection reset by peer")
        return reply(request, code, out)

    def answer(self, m, path, q, body):
        p = path.removeprefix(f"/accounts/{ACC}")
        if p == "/summary":
            return 200, {"account": {"id": ACC, "currency": "USD", "balance": "100000", "marginAvailable": "100000", "hedgingEnabled": False, "lastTransactionID": "1", "NAV": "100000"}}
        if p == "/instruments":
            return 200, {"instruments": [{"name": s, "displayPrecision": 3 if "JPY" in s else 5, "tradeUnitsPrecision": 0, "minimumTradeSize": "1"} for s in q["instruments"].split(",")]}
        if p == "/trades":
            assert q["state"] == "ALL"
            return 200, {"trades": [dict(t) for t in reversed(self.list) if int(t["id"]) < int(q.get("beforeID", 10**9))][:int(q["count"])]}
        if p == "/pendingOrders":
            return 200, {"orders": self.orders + [{"id": f"s{t['id']}", "type": "STOP_LOSS", "tradeID": t["id"]} for t in self.list if t["state"] == "OPEN"]}
        if p == "/pricing":
            b, a = self.quote(q["instruments"])
            return 200, {"prices": [{"time": self.ts(), "tradeable": True, "bids": [{"price": str(b)}], "asks": [{"price": str(a)}]}]}
        if p.endswith("/candles"):
            x, k = self.px[p.split("/")[2]], self.k - (30 if self.closed_market else 0)
            rows = []
            for j in range(max(0, k + 1 - int(q["count"])), k + 1):
                o, c = x[j], x[j + 1] if j < k else x[j]
                z = {"o": o, "c": c, "h": max(o, c), "l": min(o, c)}
                rows.append({"time": datetime.fromtimestamp(T0 + j * HOUR, UTC).strftime("%Y-%m-%dT%H:%M:%S.000000000Z"), "complete": j < k, "bid": {a: str(v) for a, v in z.items()}, "ask": {a: str(v) for a, v in z.items()}})
            return 200, {"candles": rows}
        if p == "/orders" and m == "POST":
            o = body["order"]
            i, (_, a) = self.id(), self.quote(o["instrument"])
            assert a <= D(o["priceBound"]) and D(o["units"]) == int(D(o["units"])) > 0
            self.list.append({"id": i, "instrument": o["instrument"], "price": str(a), "openTime": self.ts(), "initialUnits": o["units"], "currentUnits": o["units"], "state": "OPEN", "realizedPL": "0", "unrealizedPL": "0", "financing": "0",
                              "clientExtensions": o["tradeClientExtensions"], "stopLossOrder": {"price": o["stopLossOnFill"]["price"]}})
            self.tx[i] = {"id": i, "type": "ORDER_FILL", "reason": "MARKET_ORDER", "halfSpreadCost": "0.05"}
            return 201, {"orderFillTransaction": self.tx[i]}
        if p.startswith("/trades/") and p.endswith("/close"):
            t = next(t for t in self.list if t["id"] == p.split("/")[2])
            self.end(t, self.quote(t["instrument"])[0], "MARKET_ORDER_TRADE_CLOSE")
            return 200, {"orderFillTransaction": {}}
        if p.startswith("/transactions/"):
            return 200, {"transaction": self.tx[p.split("/")[2]]}
        raise AssertionError((m, path))


@pytest.fixture
def ex(monkeypatch):
    monkeypatch.setattr(hourly, "BARS", 240)                            # shorter than real, only to save time
    return Exchange()


def bot(ex, tmp_path):
    return HourlyRunner(Oanda("token-token", ACC, transport=ex), tmp_path / "state", tmp_path, now=ex.now, log=lambda m: None)


def until_open(ex, tmp_path):
    for _ in range(150):
        doc = bot(ex, tmp_path).run()
        if doc["open"]:
            return doc
        ex.tick()
    raise AssertionError("no trade")


def test_trades_are_those_of_the_tested_rule(ex, tmp_path):
    """150 hourly starts against a plain loop over the same signals, with the same moments of purchase and sale."""
    active = hourly.rules_module()
    for _ in range(150):
        bot(ex, tmp_path).run()
        ex.tick()
    got = {p: [(datetime.strptime(t["openTime"][:13], "%Y-%m-%dT%H"), t["closeTime"][:13] if "closeTime" in t else None) for t in ex.list if t["instrument"] == p] for p in PAIRS}
    want = {}
    for p in PAIRS:
        x, out, held, closed = ex.px[p], [], None, -1
        for k in range(700, 850):                                       # hour k opens, bars up to k - 1 are finished
            o, c = x[max(0, k + 1 - hourly.BARS):k], x[max(0, k + 1 - hourly.BARS) + 1:k + 1]
            b = active.Candles(np.arange(k - len(o), k) * 3600.0 + T0, o, np.maximum(o, c), np.minimum(o, c), c, np.zeros(len(o)))
            buy, leave, dist = active.signals("rsi2", b, "1h", up=True)
            at = datetime.fromtimestamp(T0 + k * HOUR, UTC)
            if held and D(f"{x[k] * (1 - HALF):.5f}") <= held[1]:
                out[-1][1], held, closed = f"{at:%Y-%m-%dT%H}", None, k
            elif held and leave[-1]:
                out[-1][1], held, closed = f"{at:%Y-%m-%dT%H}", None, k
            elif held is None and buy[-1] and closed < k:
                mid = sum(D(f"{x[k] * (1 + s * HALF):.5f}") for s in (-1, 1)) / 2
                tick = D("0.001") if p == "USD_JPY" else D("0.00001")
                held = (k, (mid - D(str(float(dist[-1])))) // tick * tick)
                out.append([at.replace(tzinfo=None), None])
        want[p] = [tuple(t) for t in out]
    assert got == want and sum(map(len, got.values())) > 20


def test_size_stop_and_restart(ex, tmp_path):
    doc = until_open(ex, tmp_path)
    t = next(t for t in ex.list)
    usd = D(t["initialUnits"]) * (1 if t["instrument"].startswith("USD_") else D(t["price"]))
    assert 500 < usd <= 1000 and D(t["stopLossOrder"]["price"]) < D(t["price"])
    loss = (1 - D(t["stopLossOrder"]["price"]) / D(t["price"])) * usd
    assert loss <= D("10.5")                                            # 1% of the pair's $1,000, plus half the gap
    n = len(ex.sent)
    bot(ex, tmp_path).run()                                             # started twice in one hour: nothing is bought again
    assert len(ex.sent) == n
    assert ACC not in json.dumps(doc) and ACC not in (tmp_path / "state" / "journal.jsonl").read_text() and "token-token" not in json.dumps(doc)
    assert doc["budget_usd"] == "7000" and doc["open"][0]["stop"] == t["stopLossOrder"]["price"]


def test_check_sends_nothing(ex, tmp_path):
    said = set()
    for _ in range(60):
        said |= {x["decision"] for x in bot(ex, tmp_path).run(trade=False)["pairs"]}
        ex.tick()
    assert "BUY" in said and not ex.sent


def test_lost_reply_is_not_repeated(ex, tmp_path):
    ex.lose = 1
    for _ in range(150):
        doc = bot(ex, tmp_path).run()
        if ex.sent:
            break
        ex.tick()
    p = ex.list[0]["instrument"]
    assert next(x for x in doc["pairs"] if x["pair"] == p)["decision"] == "UNKNOWN" and doc["open"]
    n = sum(t["instrument"] == p for t in ex.list)
    bot(ex, tmp_path).run()
    assert sum(t["instrument"] == p for t in ex.list) == n == 1


def test_foreign_trades_stop_purchases_and_stay_untouched(ex, tmp_path):
    ex.list.append({"id": "2", "instrument": "EUR_USD", "price": "1.1", "openTime": ex.ts(), "initialUnits": "5", "currentUnits": "5", "state": "OPEN", "realizedPL": "0", "unrealizedPL": "0", "financing": "0", "stopLossOrder": {"price": "0.1"}})
    said = set()
    for _ in range(80):
        said |= {x["decision"] for x in bot(ex, tmp_path).run()["pairs"]}
        ex.tick()
    assert "FOREIGN" in said and "BUY" not in said and not ex.sent


def test_loss_limits_stop_purchases_until_a_person_resets(ex, tmp_path):
    until_open(ex, tmp_path)
    t = ex.list[0]
    p = t["instrument"]
    ex.end(t, D(t["price"]) * D("0.8"), "STOP_LOSS_ORDER")              # a jump far over the stop
    doc = bot(ex, tmp_path).run()
    assert next(x for x in doc["pairs"] if x["pair"] == p)["halt"] == "DRAWDOWN_HALT" and doc["halt"] is None and "stop" in doc["closed"][0]["reason_out"]
    f = tmp_path / "state" / "state.json"
    st = json.loads(f.read_text())
    st["scopes"]["PORTFOLIO"]["dd_since"] = st["scopes"][p]["dd_since"]
    f.write_text(json.dumps(st))
    said, n = set(), len(ex.list)
    for _ in range(60):
        said |= {x["decision"] for x in bot(ex, tmp_path).run()["pairs"]}
        ex.tick()
    assert "HALTED" in said and len(ex.list) == n
    with pytest.raises(NotReady):
        bot(ex, tmp_path).reset(p, "", "")
    assert "was reset by DJ" in bot(ex, tmp_path).reset(p, "DJ", "test")
    assert next(x for x in bot(ex, tmp_path).run()["pairs"] if x["pair"] == p)["halt"] is None


def test_closed_market_other_writer_and_lost_records(ex, tmp_path):
    ex.closed_market = True
    assert {x["decision"] for x in bot(ex, tmp_path).run()["pairs"]} == {"MARKET_CLOSED"} and not ex.sent
    ex.closed_market = False
    lease = LeaseStore(tmp_path / "leases.sqlite").acquire(f"oanda:{digest(['oanda', ACC], 12)}")      # what `paper oanda` holds
    with pytest.raises(LeaseHeld):
        bot(ex, tmp_path).run()
    lease.release()
    until_open(ex, tmp_path)
    (tmp_path / "state" / "state.json").unlink()
    with pytest.raises(NotReady, match="no memory"):
        bot(ex, tmp_path).run()
    with pytest.raises(NotReady, match="practice account only"):
        HourlyRunner(Oanda("t" * 9, ACC, mode="live", transport=ex), tmp_path, tmp_path)


def test_wide_gap_is_refused(ex, tmp_path):
    ex.spread = 0.004
    said = set()
    for _ in range(80):
        said |= {x["decision"] for x in bot(ex, tmp_path).run()["pairs"]}
        ex.tick()
    assert "SPREAD" in said and not ex.sent



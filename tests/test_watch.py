"""The live watcher against a simulated OANDA: what it shows, and that it can only read."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from horizonlab import watch
from horizonlab.adapters import hourly
from horizonlab.watch import PAIRS, Reader, Refused, Watcher

ACC = "101-001-1-001"


def trade(i, pair="EUR_USD", tag="wick-hourly", **kw):
    return {"id": str(i), "instrument": pair, "price": "1.10000", "openTime": "2026-03-02T10:04:00.123456789Z", "initialUnits": "900", "state": "OPEN", "realizedPL": "0", "financing": "0", "unrealizedPL": "1.25",
            "clientExtensions": {"tag": tag}, "stopLossOrder": {"price": "1.09000", "state": "PENDING"}} | kw


class Fake:
    """Stands in for the connection. Keeps what was asked."""

    def __init__(self):
        self.asked, self.trades, self.last, self.status, self.down, self.tradeable, self.bid = [], [trade(5)], "5", 200, False, True, 1.1

    def request(self, method, url, headers=None, body=None):
        assert body is None
        self.asked.append((method, url))
        self.url = url
        if self.down:
            raise ConnectionResetError

    def getresponse(self):
        path = self.url.split("?")[0].removeprefix("/v3").replace(f"/accounts/{ACC}", "")
        doc = ({"accounts": [{"id": ACC}]} if path == "/accounts" else {"candles": [{"mid": {"c": "1.09"}}] * 3} if path.endswith("/candles")
               else {"account": {"id": ACC, "lastTransactionID": self.last, "openTradeCount": sum(t["state"] == "OPEN" for t in self.trades)}} if path == "/summary"
               else {"trades": [t for t in self.trades if path == "/trades" or t["state"] == "OPEN"]} if path in ("/trades", "/openTrades")
               else {"prices": [{"instrument": p, "time": "2026-03-02T10:05:00.5Z", "tradeable": self.tradeable, "bids": [{"price": str(self.bid)}], "asks": [{"price": str(self.bid + .0002)}]} for p in reversed(PAIRS)]})
        r = type("R", (), {})()
        r.status, r.read = self.status, lambda: json.dumps(doc).encode()
        return r

    def close(self):
        pass


@pytest.fixture
def w():
    f = Fake()
    x = Watcher(Reader("secret-token", lambda: f))
    x.f = f
    x.start()
    x.look()
    return x


def test_same_bot_as_the_hourly_runner():
    assert (watch.PAIRS, watch.TAG, watch.BUDGET) == (hourly.PAIRS, hourly.TAG, hourly.BUDGET)


def test_open_trade_then_its_stop_between_two_hours(w):
    assert w.state["live"] and w.state["value"] == "7001.25" and [q["pair"] for q in w.state["prices"]] == list(PAIRS)
    w.f.trades[0]["unrealizedPL"] = "2.50"                   # only the price moved, no new transaction
    w.look()
    assert w.state["result"] == "2.50"
    w.f.trades[0] |= {"state": "CLOSED", "unrealizedPL": "0", "realizedPL": "-9.00", "financing": "-0.01", "closeTime": "2026-03-02T10:31:07.9Z", "averageClosePrice": "1.09000", "stopLossOrder": {"price": "1.09000", "state": "FILLED"}}
    w.f.last = "6"
    w.look()
    assert not w.state["open"] and w.state["closed"][0] | {"result": "-9.01", "at_stop": True, "sold_at": "2026-03-02T10:31:07Z"} == w.state["closed"][0]


def test_trades_of_others_are_named_but_not_counted(w):
    w.f.trades.append(trade(7, tag="somebody"))
    w.f.last = "7"
    w.look()
    assert w.state["other"] == 1 and len(w.state["open"]) == 1 and w.state["result"] == "1.25"


def test_line_holds_one_point_for_each_minute(w, monkeypatch):
    n, now = len(w.state["prices"][0]["line"]), watch.time.time() + 3600
    monkeypatch.setattr(watch.time, "time", lambda: now)
    for w.f.bid in (1.2, 1.3, 1.4):
        w.look()
    line = w.state["prices"][0]["line"]
    assert len(line) == n + 1 and line[-1] == pytest.approx(1.4001)


def test_closed_market_adds_nothing_to_the_line(w):
    n = len(w.state["prices"][0]["line"])
    w.f.tradeable, w.f.bid = False, 1.2
    w.look()
    assert len(w.state["prices"][0]["line"]) == n and not w.state["prices"][0]["open"]


def test_it_can_only_read_from_the_practice_host(w):
    assert {m for m, _ in w.f.asked} == {"GET"}
    source = open(watch.__file__).read()
    assert source.count(".request(") == 1 and '.request("GET"' in source and "fxtrade" not in source
    assert watch.HOST == "api-fxpractice.oanda.com" and Reader._connect().host in (watch.HOST, urllib.request.getproxies().get("https", "").split("//")[-1].split(":")[0])


def test_a_lost_connection_or_refused_key_is_not_shown_as_live(w):
    def once():
        stop = threading.Event()
        t = threading.Thread(target=w.run, args=(0.01, stop))
        t.start()
        for _ in range(200):
            if not w.state["live"]:
                break
            stop.wait(0.01)
        stop.set()
        t.join(5)
    w.f.down = True
    once()
    assert w.state["text"].startswith("No answer") and w.state["value"] == "7001.25"
    w.f.down, w.f.status = False, 401
    with pytest.raises(Refused, match="key"):
        w.look()


def test_page_is_local_reads_only_and_holds_no_secret(w):
    s = watch.server(w, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert s.server_address[0] == "127.0.0.1"
        url = f"http://localhost:{s.server_port}"
        text = urllib.request.urlopen(url + "/state").read().decode()
        assert json.loads(text)["age"] < 5 and ACC not in text and "secret-token" not in text
        assert b"Wick live watcher" in urllib.request.urlopen(url + "/").read()
        for req, code in ((urllib.request.Request(url + "/state", headers={"Host": "elsewhere.example"}), 403), (urllib.request.Request(url + "/state", data=b"{}"), 501)):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            assert e.value.code == code
    finally:
        s.shutdown()
        s.server_close()


def test_key_goes_into_env_for_this_user_only(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# mine\nOANDA_PRACTICE_TOKEN='old'\nLLM_PROVIDER=none\n")
    for n in watch.NAMES:
        monkeypatch.delenv(n, raising=False)
    assert watch.find_key(env, False) == "old"
    watch.save_key(env, "new")
    assert env.stat().st_mode & 0o777 == 0o600 and env.read_text().startswith("# mine\nOANDA_PRACTICE_TOKEN='old'\n") and watch.find_key(env, False) == "new"

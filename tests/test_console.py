"""The owner's controls: what a button does to the engine, that one press acts once, and who may press."""
import json
import re
import sqlite3
import threading
import urllib.error
import urllib.request
from datetime import timedelta

import pytest
import requests

from fakes import FakeExchange, SteppingClock
from horizonlab import realmarket
from horizonlab.audit import audit
from horizonlab.config import ROOT
from horizonlab.console import Desk, run_bot, server
from horizonlab.control import LEVELS, Control
from horizonlab.simulator import Simulator
from horizonlab.util import D
from test_paper_runner import CASES, Script, runner


class Steady(Script):
    """The same signal every time it is asked, as a rule gives on the same bar."""

    def scan(self, *a):
        self.used = False
        return super().scan(*a)


class Tick:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def sim(tmp_path):
    t = Tick()
    s = Simulator(tmp_path / "p.sqlite", tick=t)
    s.t = t
    return s


def until(sim, ok, most=3000):
    for _ in range(most):
        if ok():
            return
        sim.step()
    raise AssertionError("it never happened")


def rows(sim, sql):
    return [tuple(r) for r in sim.store.all(sql)]


def first(sim) -> str:
    until(sim, lambda: sim.control.previews)
    return next(iter(sim.control.previews))


def clean(sim, tmp_path, file="p.sqlite"):
    sim.eng.finish(sim.eng.now())
    assert not [k.name for k in audit(sqlite3.connect(tmp_path / file), "practice") if k.problems]


def test_approval_sends_the_shown_order_once(sim, tmp_path):
    pid, c = first(sim), sim.control
    shown = next(p for p in sim.state()["previews"] if p["id"] == pid)
    assert not rows(sim, "SELECT * FROM orders") and not sim.step()          # nothing is sent and time waits for the answer
    a = c.command("press-one", "approve", pid)
    assert a["ok"] and c.command("press-one", "approve", pid) is a           # the same press again
    assert not c.command("press-two", "approve", pid)["ok"]                  # a second press on the same preview
    got = [json.loads(r[0]) for r in rows(sim, "SELECT doc FROM orders")]
    assert len(got) == 1 and got[0]["qty"] == shown["qty"] and D(got[0]["price_bound"]) == D(shown["limit"]) and got[0]["purpose"] == "entry"
    clean(sim, tmp_path)


def test_decline_and_no_answer_send_nothing(sim):
    c = sim.control
    c.command("press-1", "decline", first(sim))
    pid = first(sim)
    c.previews[pid].sc.expires = sim.eng.now()
    c.expire()
    assert not rows(sim, "SELECT * FROM orders")
    assert {r[0] for r in rows(sim, "SELECT reason_code FROM decisions WHERE reason_code LIKE '%OWNER' OR reason_code='NOT_APPROVED_IN_TIME'")} == {"DECLINED_BY_OWNER", "NOT_APPROVED_IN_TIME"}


def test_trade_for_me_enters_what_waits_and_never_asks_again(sim, tmp_path):
    c = sim.control
    first(sim)
    sim.t.t = 500                                                            # also a card that is too old to approve
    assert c.command("press-1", "auto")["ok"] and not c.previews
    assert sim.eng.trades
    seen = len(sim.eng.trades)
    for _ in range(3000):
        sim.step()
        assert not c.previews
        if len(sim.eng.trades) > seen + 2:
            break
    assert len(sim.eng.trades) > seen + 2
    clean(sim, tmp_path)


def test_a_choice_that_nobody_made_does_not_switch_automatic_trading_off(sim):
    sim.control.command("press-1", "level", "safe")                          # saved while the bot was asking, but the owner never chose that
    assert Control(sim.eng, start_auto=True).auto


def test_an_old_preview_must_be_read_again(sim):
    pid, c = first(sim), sim.control
    sim.t.t = 61
    r = c.command("press-1", "approve", pid)
    assert not r["ok"] and "too old" in r["text"] and not rows(sim, "SELECT * FROM orders")
    assert c.command("press-2", "refresh", pid)["ok"] and pid not in c.previews
    assert c.command("press-3", "approve", next(reversed(c.previews)))["ok"]


def test_pause_blocks_entries_and_keeps_exits(sim, tmp_path):
    c = sim.control
    c.command("press-1", "approve", first(sim))
    for p in list(c.previews):
        c.command("no" + p, "decline", p)
    until(sim, lambda: any(t.status == "OPEN" for t in sim.eng.trades.values()))
    c.command("press-2", "pause")
    n = len(sim.eng.trades)
    c.auto = True                                                            # pause is stronger than automatic trading
    until(sim, lambda: all(t.status != "OPEN" for t in sim.eng.trades.values()))
    until(sim, lambda: rows(sim, "SELECT 1 FROM decisions WHERE reason_code='PAUSED_BY_OWNER'"))
    assert len(sim.eng.trades) == n and not c.previews
    assert c.command("press-3", "resume")["ok"]
    until(sim, lambda: len(sim.eng.trades) > n)
    clean(sim, tmp_path)


def test_pause_cancels_an_entry_that_still_waits(sim):
    c = sim.control
    c.command("press-1", "approve", first(sim))
    assert "1 waiting entry order" in c.command("press-2", "pause")["text"]
    for _ in range(3):
        sim.step()
    assert [t.status for t in sim.eng.trades.values()] == ["CANCELED"]


def test_close_uses_the_normal_exit_once(sim, tmp_path):
    c = sim.control
    c.command("press-1", "approve", first(sim))
    for p in list(c.previews):
        c.command("no" + p, "decline", p)
    until(sim, lambda: any(t.status == "OPEN" for t in sim.eng.trades.values()))
    assert c.command("press-2", "close", "T0001")["ok"] and not c.command("press-3", "close", "T0001")["ok"]
    until(sim, lambda: sim.eng.trades["practice:T0001"].status == "CLOSED")
    assert sim.eng.trades["practice:T0001"].exit_reason == "MANUAL"
    assert len(rows(sim, "SELECT 1 FROM orders WHERE json_extract(doc,'$.purpose')='exit'")) == 1
    clean(sim, tmp_path)


def test_choice_and_pause_survive_a_restart_and_unknown_buttons_are_refused(sim):
    c = sim.control
    assert not c.auto and c.command("press-1", "auto")["ok"] and c.command("press-2", "pause")["ok"]
    again = Control(sim.eng)
    assert again.auto and again.pause_flag
    assert c.command("press-5", "ask")["ok"] and not Control(sim.eng, start_auto=True).auto      # a chosen Ask me first stays too
    assert c.command("press-6", "auto")["ok"] and not c.pause_flag                               # trade for me also ends a pause
    assert not c.command("press-3", "go_live")["ok"] and not c.command("press-4", "reset_halt", "BTC/USDT")["ok"]
    assert len(rows(sim, "SELECT 1 FROM journal WHERE event_type='OWNER_COMMAND'")) == 6


def call(s, path, body=None, key="right-key"):
    r = urllib.request.Request(f"http://127.0.0.1:{s.server_port}{path}", data=json.dumps(body).encode() if body is not None else None, headers={"X-Wick-Key": key})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=10) as x:
            return x.status, x.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


@pytest.mark.parametrize("asks", [True, False])
def test_page_on_the_practice_account_runner(tmp_path, asks):
    """The whole path on a simulated broker: page, approval or the bot by itself, order at the broker, fill, close, stop."""
    sym, px, review = CASES["oanda"]
    clock = SteppingClock(review - timedelta(minutes=1))
    ex = FakeExchange(clock, px)
    r, desk = runner("oanda", tmp_path, ex, clock), Desk()
    start = r.start

    def begin(until):
        eng = start(until)
        eng.signals, eng.cfg = Steady(px), eng.cfg.model_copy(update={"entry_gate": False})
        return eng
    r.start = begin
    s = server(desk, "right-key", "127.0.0.1", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    real, seen = desk.serve_presses, {}

    def later(seconds, publish):                                             # the clock only moves when the round is over
        st = json.loads(desk.text)
        todo = None
        if asks and "ask" not in seen:
            todo = ("ask", "")
        elif st["previews"] and "approve" not in seen:
            todo = ("approve", st["previews"][0]["id"])
        elif any(t["status"] == "OPEN" for t in st["trades"]) and "close" not in seen:
            todo = ("close", st["trades"][0]["id"])
        elif any(t["status"] == "CLOSED" for t in st["trades"]):
            todo = ("stop", "")
        if todo:
            t = threading.Thread(target=lambda: seen.__setitem__(todo[0], json.loads(call(s, "/api/command", {"press": "press-" + todo[0], "name": todo[0], "arg": todo[1]})[1])))
            t.start()
            real(0.5, publish)
            t.join()
        clock.sleep(20)
    desk.serve_presses = later
    try:
        assert call(s, "/api/state", key="wrong")[0] == 403 and call(s, "/api/command", {"press": "press-0", "name": "pause"}, key="")[0] == 403
        assert call(s, "/")[0] == 200 and call(s, "/../control.py")[0] == 404 and call(s, "/api/command", {"name": 1})[0] == 400
        run_bot(desk, r, 3)
    finally:
        s.shutdown()
        s.server_close()
    assert set(seen) == ({"ask", "approve"} if asks else set()) | {"close", "stop"} and all(x["ok"] for x in seen.values()), seen
    assert [o.state for o in ex.orders.values()] == ["FILLED", "FILLED"] and not ex.pos.get(sym)
    c = sqlite3.connect(tmp_path / "paper.sqlite")
    assert not [k.name for k in audit(c, "paper-oanda") if k.problems]


def test_live_money_has_no_way_in():
    text = "".join((ROOT / "src/horizonlab" / f).read_text() for f in ("control.py", "console.py", "simulator.py"))
    assert not re.search(r"live_gate|require_live|Mode\.LIVE|LIVE_TRADING", text)

    class Live:
        mode = "live"
    with pytest.raises(ValueError, match="paper and shadow"):
        run_bot(Desk(), Live(), 1)




@pytest.mark.parametrize("name", ["safe", "balanced"])
def test_a_trading_style_only_makes_new_trades_smaller(tmp_path, name):
    def shown(level):
        s = Simulator(tmp_path / f"{level}.sqlite", tick=Tick(), start_level=level)
        first(s)
        return s, s.state()["previews"]
    full, (s, got) = shown("aggressive")[1], shown(name)
    assert [p["symbol"] for p in got] == [p["symbol"] for p in full]
    for a, b in zip(got, full):
        r, share = s.eng.broker.rules(a["symbol"]), LEVELS[name][0]
        assert D(a["qty"]) <= D(b["qty"])
        assert abs(D(a["qty"]) - D(b["qty"]) * share) <= r.qty_step or D(a["qty"]) * D(a["price"]) <= r.min_notional * D("1.15")
        assert D(a["costs"]) <= D(b["costs"]) and D(a["total"]) <= D(b["total"])
    c = s.control
    assert c.command("press-one", "approve", got[0]["id"])["ok"]
    assert json.loads(rows(s, "SELECT doc FROM orders")[0][0])["qty"] == got[0]["qty"]
    clean(s, tmp_path, f"{name}.sqlite")


def test_the_style_stops_new_entries_after_its_loss_and_is_remembered(sim):
    c, pid = sim.control, first(sim)
    assert c.command("press-1", "level", "safe")["ok"] and not c.command("press-2", "level", "reckless")["ok"]
    sc = sim.eng.scopes["PORTFOLIO"]
    sc.day_start = sc.hwm = sim.eng._portfolio_equity() / D("0.975")         # 2.5% down today
    r = c.command("press-3", "approve", pid)
    assert not r["ok"] and "2%" in r["text"] and not rows(sim, "SELECT * FROM orders")
    assert c.state()["level_stop"] and Control(sim.eng).level == "safe"
    c.command("press-4", "level", "balanced")
    assert c.state()["level_stop"] is None


class Reply:
    def __init__(self, data=None, content=b""):
        self.data, self.content = data, content

    def json(self):
        return self.data


def test_real_market_names_its_source_and_never_invents_a_price():
    asked, down = [], []

    def get(url, params):
        asked.append(url)
        if down:
            raise requests.ConnectionError
        if url.endswith("/24hr"):
            return Reply([{"symbol": s, "lastPrice": "10", "priceChangePercent": "-1.5", "lowPrice": "9", "highPrice": "11", "closeTime": 1767225600000} for s in realmarket.CRYPTO])
        if url.endswith("/klines"):
            return Reply([[0, "", "", "", "9.5"], [0, "", "", "", "10"]])
        day = lambda d, usd: f"<Cube time='{d}'>" + "".join(f"<Cube currency='{c}' rate='{r}'/>" for c, r in (("USD", usd), ("GBP", "0.8"), ("JPY", "160"), ("CHF", "0.9"), ("AUD", "1.6"), ("CAD", "1.5"))) + "</Cube>"   # noqa: E731
        return Reply(content=f"<Envelope><Cube>{day('2026-01-02', '1.10')}{day('2026-01-01', '1.00')}</Cube></Envelope>".encode())

    t = Tick()
    m = realmarket.RealMarket(get, t)
    crypto, fx, stocks = m.read()["groups"]
    assert "Binance" in crypto["source"] and crypto["at"] == "2026-01-01T00:00:00Z" and crypto["rows"][0]["price"] == 10
    assert "European Central Bank" in fx["source"] and fx["at"] == "2026-01-02" and round(fx["rows"][0]["change"], 6) == 10 and fx["rows"][1]["price"] == 1.375
    assert not stocks["rows"] and stocks["error"]
    n = len(asked)
    m.read()
    assert len(asked) == n                                                   # not asked again at once
    down.append(1)
    t.t = 4000
    crypto = m.read()["groups"][0]
    assert crypto["error"] and crypto["at"] == "2026-01-01T00:00:00Z" and crypto["rows"]
    empty = realmarket.RealMarket(get, t).read()["groups"][0]
    assert empty["error"] and not empty["rows"]


def test_the_bottom_line_repeats_what_was_decided(sim):
    c, eng = sim.control, sim.eng
    word = lambda s: next(b for b in c.state()["bottom"] if b["symbol"] == s)   # noqa: E731
    assert word("BTC/USDT")["word"] == "WAIT" and "first daily check" in word("BTC/USDT")["why"]
    pid = first(sim)
    s = c.previews[pid].c.symbol
    b = word(s)
    assert b["word"] == "BUY NOW" and c.previews[pid].c.signal.thesis in b["why"] and b["record"] == {"n": 0, "won": 0, "mean": None, "sure": "Low"}
    assert D(next(p for p in c.state()["previews"] if p["id"] == pid)["risk"]) > 0
    skipped = next(x for x in eng.cfg.symbols if all(p.c.symbol != x for p in c.previews.values()))
    why = word(skipped)
    assert why["word"] == "WAIT" and rows(sim, f"SELECT 1 FROM decisions WHERE symbol='{skipped}' AND action='SKIP' AND instr('{why['why'].replace(chr(39), chr(39) * 2)}', reason)")
    sim.t.t = 61
    assert word(s)["word"] == "WAIT"                                         # an old preview is no advice any more
    c.command("press-1", "refresh", pid)
    c.command("press-2", "approve", next(k for k, p in c.previews.items() if p.c.symbol == s))
    assert word(s)["word"] == "WAIT"
    for p in list(c.previews):
        c.command("no" + p, "decline", p)
    until(sim, lambda: any(t.status == "OPEN" for t in eng.open.values()))
    assert word(s)["word"] == "HOLD"
    c.command("press-3", "pause")
    assert word(s)["word"] == "HOLD" and word(skipped)["word"] == "PAUSE"
    c.command("press-4", "close_all")
    assert word(s)["word"] == "SELL"
    until(sim, lambda: not eng.open)
    assert word(s)["record"]["n"] == 1


def test_the_console_continues_the_same_paper_run_as_the_paper_command(monkeypatch, tmp_path):
    from horizonlab import cli
    from horizonlab.adapters import paper
    made = []

    class Fake:
        def __init__(self, venue, home, **kw):
            made.append(kw)
            raise paper.MissingCredentials("no key")
    monkeypatch.setattr(paper, "PaperRunner", Fake)
    monkeypatch.setattr(paper, "connect", lambda *a: None)
    assert cli.main(["--home", str(tmp_path), "console", "oanda", "--paper"]) == 2
    assert cli.main(["--home", str(tmp_path), "console", "oanda", "--paper", "--budget", "10"]) == 2
    assert [(m["run_id"], m["budget_usd"]) for m in made] == [("paper-oanda-1000", 1000), ("paper-oanda", 10)]


def test_the_console_gives_each_coin_a_thousand_simulated_dollars(monkeypatch, tmp_path):
    from horizonlab import cli
    from horizonlab.adapters import paper, shadow
    made = []

    class Fake:
        def __init__(self, venue, home, **kw):
            made.append((kw["run_id"], kw["budget_usd"]))
            raise paper.MissingCredentials("stop here")
    monkeypatch.setattr(shadow, "ShadowRunner", Fake)
    monkeypatch.setattr(shadow, "connect_shadow", lambda *a: None)
    assert cli.main(["--home", str(tmp_path), "console", "binance"]) == 2
    assert cli.main(["--home", str(tmp_path), "console", "binance", "--budget", "10"]) == 2
    assert made == [("shadow-binance-1000", 1000), ("shadow-binance", 10)]

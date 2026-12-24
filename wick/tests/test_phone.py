"""The phone app's side of Python: first start, key store, saved history, notifications, and rest between two looks. Offline."""
from __future__ import annotations

import json
import sys
import threading
import time
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
from test_app import NOW, Settings, World

from wick_companion import keys, pace, phone
from wick_companion.bots import BOTS, CRYPTO


class Host:
    """The shell of the phone."""

    def __init__(self):
        self.keys, self.heard, self.locked = {}, [], False

    def __call__(self, what, arg):
        m = json.loads(arg)
        if what.startswith("key_"):
            if self.locked:
                return '{"error": "locked"}'
            if what == "key_get":
                return json.dumps({"value": self.keys.get(m["name"])})
            self.keys.pop(m["name"], None) if what == "key_forget" else self.keys.__setitem__(m["name"], m["value"])
            return "{}"
        self.heard.append((what, m))
        return "{}"

    def notes(self):
        return [m for w, m in self.heard if w == "notify"]


@pytest.fixture
def host(monkeypatch):
    h = Host()
    monkeypatch.setattr(keys, "STORE", phone.HostStore(h))
    yield h
    pace.AWAKE.set()


@pytest.fixture
def app(tmp_path, host, monkeypatch):
    w = World("drake")
    a = phone.PhoneApp(Settings(model="drake"), tmp_path, feeds=w.f, log=lambda s: None, host=host, system="android", threads=False)
    a.w = w
    monkeypatch.setattr(phone, "APP", a)
    yield a
    a.close()


def ask(what, arg=""):
    return json.loads(phone.call(what, json.dumps(arg) if isinstance(arg, dict) else arg))


def until(a, done, seconds=10):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end
        a.step()
        time.sleep(0.02)


def test_first_start_trades_by_itself_with_pretend_money_only(app, host):
    s = ask("state")
    assert s["phone"]["first"] and s["paused"] and not s["auto"]
    for _ in range(5):
        app.step()
    assert not app.practice.held()                                  # nothing happens before the owner has chosen
    assert ask("do", {"action": "begin", "key": "drake"})["ok"]
    until(app, lambda: app.practice.held())
    s = ask("state")
    assert s["auto"] and not s["paused"] and not s["phone"]["first"] and s["account"] == "practice"
    assert not [x for x in app.settings.v["auto"] if x.startswith("live:")]             # real money keeps its own switch
    n = host.notes()[0]
    assert n["title"].startswith("Vault Drake bought ") and n["text"].startswith("Practice. $")


def test_choice_survives_and_begin_does_not_change_it_again(app):
    ask("do", {"action": "begin", "key": "keycap"})
    assert app.bot.key == "keycap" and app.settings.v["auto"] == sorted(BOTS)
    ask("do", {"action": "auto", "on": False})
    ask("do", {"action": "begin", "key": "keycap"})
    assert not ask("state")["auto"]
    assert "error" in ask("do", {"action": "begin", "key": "nobody"})


def test_result_becomes_a_notification_and_streaming_hides_the_money(app, host):
    ask("do", {"action": "begin", "key": "drake"})
    until(app, lambda: len(app.practice.held()) and app.idle())
    ask("do", {"action": "pause"})
    first, second = [*app.practice.held(), None][:2]
    app.w.price(first, 50)
    until(app, lambda: first not in app.practice.held())
    n = host.notes()[-1]
    assert " sold " in n["title"] and "You lost $" in n["text"] and "Protective stop" in n["text"]
    if second:
        ask("do", {"action": "streaming", "on": True})
        app.w.price(second, 50)
        until(app, lambda: second not in app.practice.held())
        assert "$" not in host.notes()[-1]["text"]


def test_keys_go_to_the_phones_store(host):
    keys.save("oanda-practice", "a" * 40, "")
    assert keys.load("oanda-practice")[0] == "a" * 40 and list(host.keys) == ["oanda-practice"]
    host.locked = True
    assert keys.load("oanda-practice") is None
    with pytest.raises(keys.NoStore):
        keys.save("oanda-practice", "b" * 40, "")
    host.locked = False
    keys.forget("oanda-practice")
    assert host.keys == {}


def test_page_files_and_nothing_else(app):
    assert b"app.js" in phone.call("page", "") and phone.call("page", "app.css") and phone.call("page", "../phone.py") == b"" and phone.call("page", "../../pyproject.toml") == b""
    assert "error" in ask("do", "not json") and "error" in ask("do", "[1]")


def test_it_rests_after_a_look_and_wakes_for_the_owner(app):
    app.w.f.get = lambda *a: (_ for _ in ()).throw(OSError("offline"))
    threading.Thread(target=app.run, daemon=True).start()
    ask("front")
    t = time.monotonic()
    out = ask("back", "8")
    assert time.monotonic() - t < 9 and not pace.AWAKE.is_set() and "Vault Drake" in out["title"]
    time.sleep(1.2)                                                 # the threads reach their resting place
    n = app.feeds.rounds
    time.sleep(2.5)
    assert app.feeds.rounds == n                                    # no request while it rests
    ask("look", "8")
    assert app.feeds.rounds >= n + 2 and not pace.AWAKE.is_set() and ask("state")["phone"]["looked"]
    ask("front")
    ask("look", "5")
    assert pace.AWAKE.is_set()                                      # the page is open: a look does not send it to sleep


def test_an_error_is_told_once_and_does_not_end_the_loop(app, host, monkeypatch):
    monkeypatch.setattr(app.stop, "wait", lambda s: None)
    monkeypatch.setattr(app.bridge, "tick", lambda: 1 / 0)
    app.step()
    app.step()
    assert [n["title"] for n in host.notes()] == ["Wick has a problem"]
    monkeypatch.undo()
    app.step()
    assert app.broken == ""


def test_closing_does_not_hang_while_resting(app):
    app.w.f.get = lambda *a: (_ for _ in ()).throw(OSError("offline"))
    threading.Thread(target=app.run, daemon=True).start()
    pace.AWAKE.clear()
    app.stop.set()
    app.feeds.close()
    time.sleep(1.5)
    assert not [t for t in threading.enumerate() if t.name == "prices" and t.is_alive()]


def test_no_rest_before_the_stop_is_at_the_platform(app, monkeypatch):
    class Desk(phone.AtPlatform):
        def __init__(self): self.safe = False
        broker = type("R", (), {"parts": [], "at": lambda s, x: True})()
        def held(self): return ["BTC/USD"]
        def missing(self, s): return False
        def guarded(self, s): return self.safe
    d = Desk()
    monkeypatch.setattr(app, "desks", lambda: [d])
    assert app.bare()
    d.safe = True
    assert not app.bare()


def test_summary_says_whether_looks_are_needed(app):
    assert not ask("summary")["needed"]                             # nobody has started it yet
    ask("do", {"action": "begin", "key": "drake"})
    app.step()
    assert ask("summary") | {"text": ""} == {"title": "Vault Drake is trading for you", "text": "", "paused": False, "needed": True}
    ask("do", {"action": "pause"})
    assert not ask("summary")["needed"] or app.practice.held()


class Net:
    """Alpaca's answers for coins."""

    def __init__(self, now):
        self.now, self.urls = now, []

    def __call__(self, url, headers=None):
        self.urls.append(url)
        syms = CRYPTO
        if "latest/quotes" in url:
            return json.dumps({"quotes": {s: {"bp": 10, "ap": 10.01, "t": f"{self.now():%Y-%m-%dT%H:%M:%SZ}"} for s in syms}}).encode()
        n, step = (400, timedelta(days=1)) if "1Day" in url else (300, timedelta(hours=4))
        at = self.now().replace(minute=0, second=0, microsecond=0)
        at = at.replace(hour=0) if "1Day" in url else at.replace(hour=at.hour // 4 * 4)
        start = url.split("start=")[1][:10]
        rows = [{"t": f"{at - i * step:%Y-%m-%dT%H:%M:%SZ}", "h": 11, "l": 9, "c": 10} for i in range(n, -1, -1)]
        return json.dumps({"bars": {s: [r for r in rows if r["t"][:10] >= start] for s in syms}, "next_page_token": None}).encode()


def test_history_is_kept_between_starts_and_days_are_read_once_a_day(tmp_path):
    clock = [NOW]
    net = Net(lambda: clock[0])

    def new():
        f = phone.SavedFeeds(tmp_path, get=net, now=lambda: clock[0])
        f.watch(CRYPTO, True)
        f.refresh()
        return f
    f = new()
    days, four = f.bars["BTC/USD"], f.four["BTC/USD"]
    assert len(days.day) == 400 and sum("1Day" in u for u in net.urls) == 1
    net.urls.clear()
    f = new()                                                       # a second start on the same day
    assert not any("1Day" in u for u in net.urls) and f.bars["BTC/USD"].day == days.day and np.array_equal(f.four["BTC/USD"].c, four.c)
    clock[0] += timedelta(days=1)
    net.urls.clear()
    f.again()
    f.refresh()                                                     # a new day brings a new finished bar
    assert sum("1Day" in u for u in net.urls) == 1 and f.bars["BTC/USD"].day[-1] == "2026-12-22" and f.four["BTC/USD"].day[-1] > four.day[-1]
    clock[0] += timedelta(days=40)
    assert not phone.SavedFeeds(tmp_path, get=net, now=lambda: clock[0]).four          # too old: a gap would stay
    (tmp_path / "days.json").write_text("broken")
    assert not phone.SavedFeeds(tmp_path, get=net, now=lambda: clock[0]).bars


def test_time_goes_on_during_sleep():
    a = pace.now()
    assert 0 <= pace.now() - a < 1
    if sys.platform.startswith("linux"):
        assert abs(pace.now() - time.clock_gettime(time.CLOCK_BOOTTIME)) < 1


def test_phone_has_no_words_for_a_computer():
    js = (Path(phone.__file__).parent / "web" / "app.js").read_text()
    assert "this computer" not in js.replace("or a computer", "")

"""The edition for the App Store: it can be made, it trades with pretend money, and nothing in it can reach an account. Offline."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1] / "phone" / "practice"
sys.path.insert(0, str(HERE))
import make  # noqa: E402

USE = r'''
import json, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
import numpy as np
from wick_companion import app, feeds, keys, pace, phone, rules, settings, terms
from wick_companion.bots import BOTS, kind
heard, asked = [], []
def host(what, arg):
    heard.append(what)
    return "{}"
def get(url, *a):
    asked.append(url)
    raise OSError("offline")
now = datetime.now(timezone.utc)
home = Path(tempfile.mkdtemp())
f = phone.SavedFeeds(home / "prices", get=get, now=lambda: now)
f.pause = 0
class S(settings.Settings):
    def __init__(self): self.v = {}
    def save(self, k, v): self.v[k] = v
def world(bot):
    for s in BOTS[bot].symbols:
        c = np.linspace(50, 100, 300)
        days = [f"{now - timedelta(days=300 - i):%Y-%m-%d}" for i in range(300)]
        f.bars[s] = rules.Bars(days, c * 1.05, c * 0.999, c)               # closed near its low, above its average
        f.quotes[s] = feeds.Quote(D(100), D(100), now, kind(s))
world("tux")
x = phone.PhoneApp(S(), home, feeds=f, log=lambda s: None, host=host, system="ios", threads=False)
phone.APP = x
def ask(m):
    return json.loads(phone.call("do", json.dumps(m)))
out = {"bots": list(BOTS), "first": x.state()["first"]}
out["agree"] = ask({"action": "agree", "version": terms.VERSION, "yes": True})
out["begin"] = ask({"action": "begin", "key": "tux", "on": True})
for _ in range(400):
    x.step()
    if x.bridge.desk.held(): break
    time.sleep(0.02)
s = json.loads(phone.call("state"))
out |= {"held": len(s["holdings"]), "mode": x.bridge.desk.mode, "platforms": s["live"]["platforms"], "account": s["account"], "source": s["sources"]["crypto"]["credit"]}
ask({"action": "pause"})
for _ in range(400):                                    # the next purchase may be on its way already
    if x.idle(): break
    x.step(); time.sleep(0.02)
out["night"] = ask({"action": "bot", "key": "nightveil"})
out["refused"] = {a: ask({"action": a, "platform": "oanda", "key": "k", "secret": "s", "to": "live", "yes": True, "code": "x", "order": 1, "day": 1, "total": 1, "loss": 1}) for a in
    ("connect", "sign_in", "first_trade", "live_start", "account", "rehearse", "plus_code", "ai_outside", "alert_phone")}
out["after"] = [x.live is None, x.demo is None, x.rehearsal is None, x.state()["account"]]
f.watch(tuple(s for b in BOTS.values() for s in b.symbols))
f.bars.clear(); f.refresh()
out["asked"] = sorted({u.split("/")[2] for u in asked})
out["heard"] = sorted(set(heard))
print(json.dumps(out))
'''


@pytest.fixture(scope="module")
def edition(tmp_path_factory):
    d = tmp_path_factory.mktemp("edition")
    return d, make.make(d)


def test_it_trades_with_pretend_money_and_nothing_else(edition):
    d, _ = edition
    r = subprocess.run([sys.executable, "-c", USE], cwd=d, env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(d)}, capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr[-3000:]
    o = json.loads(r.stdout.splitlines()[-1])
    assert o["bots"] == ["nightveil", "tux"] and o["first"]
    assert not o["agree"].get("error") and not o["begin"].get("error") and not o["night"].get("error")
    assert o["held"] > 0 and o["mode"] == "PAPER" and o["account"] == "practice" and o["platforms"] == []
    assert o["source"] == "Data provided by CoinLore"
    assert all(m.get("error") for m in o["refused"].values()), o["refused"]
    assert o["after"] == [True, True, True, "practice"]
    assert o["asked"] == ["api.coinlore.net", "www.ecb.europa.eu"]
    assert not [w for w in o["heard"] if w.startswith("key_")]


def test_no_other_address_is_in_it(edition):
    d, _ = edition
    found = {h for f in d.rglob("*.py") for h in re.findall(r"https?://([\w.-]+)", f.read_text())}
    assert found == {"api.coinlore.net", "www.coinlore.com", "www.ecb.europa.eu"}


def test_the_name_is_in_one_place(edition, tmp_path, monkeypatch):
    shutil.copytree(HERE, tmp_path / "practice")
    e = json.loads((HERE / "edition.json").read_text()) | {"name": "Another", "publisher": "Some Company"}
    (tmp_path / "practice" / "edition.private.json").write_text(json.dumps(e))
    monkeypatch.setattr(make, "HERE", tmp_path / "practice")
    make.make(tmp_path / "out")
    texts = {f.name: f.read_text() for f in (tmp_path / "out").rglob("*") if f.suffix in (".py", ".js", ".html")}
    assert not [n for n, t in texts.items() if re.search(r"\bWick\b", t)]
    assert "Some Company" in texts["terms.js"] and "{" + "publisher}" not in texts["terms.js"]


def test_a_store_build_wants_every_detail(tmp_path, monkeypatch):
    monkeypatch.setattr(make, "HERE", tmp_path)
    (tmp_path / "edition.json").write_text('{"name": "X", "email": ""}')
    with pytest.raises(SystemExit, match="email"):
        make.make(tmp_path / "out", store=True)


def test_a_piece_that_is_gone_stops_it():
    with pytest.raises(SystemExit):
        make.swap("abc", "x")
    with pytest.raises(SystemExit):
        make.cut_python("def a():\n    pass\n", functions=("b",))


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_is_whole(edition):
    d, _ = edition
    for f in (d / "wick_companion" / "web").glob("*.js"):
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

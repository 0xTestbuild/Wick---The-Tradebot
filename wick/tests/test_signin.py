"""Alpaca's sign-in: the app, the helper in wick/connect as it really runs, and a simulated Alpaca. Nothing reaches the internet."""
import json
import shutil
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
from test_app import Settings, World
from test_platforms import FakeAlpaca
from wick_companion import app as appmod
from wick_companion import keys, platforms, signin
from wick_companion.desk import Refused
from wick_companion.feeds import alpaca_head

WORKER = Path(__file__).resolve().parents[1] / "connect" / "worker.mjs"
TOKEN = "79500537-5796-4230-9661-7f7108877c60"
RUN = """
import {pathToFileURL} from 'node:url';
const [file, spec] = process.argv.slice(1), w = (await import(pathToFileURL(file).href)).default, q = JSON.parse(spec), seen = [];
globalThis.fetch = async (u, o) => { seen.push([u, Object.fromEntries(o.body)]); return new Response(JSON.stringify(q.bad ? {} : {access_token: '%s'}), {status: q.bad ? 401 : 200}); };
if (q.later) { const now = Date.now; Date.now = () => now() + q.later; }
const r = await w.fetch(new Request(q.url, {method: q.method, body: q.body}), {CLIENT_ID: 'wick', CLIENT_SECRET: 'top-secret', TICKET_KEY: 'k'.repeat(40)});
console.log(JSON.stringify({status: r.status, to: r.headers.get('Location'), text: await r.text(), seen}));
""" % TOKEN
node = shutil.which("node")
needs_node = pytest.mark.skipif(not node, reason="no node on this computer")

pytestmark = pytest.mark.usefixtures("shares")


def helper(url, method="GET", body=None, **kw):
    p = subprocess.run([node, "--input-type=module", "-e", RUN, "--", str(WORKER), json.dumps({"url": url, "method": method, "body": body, **kw})], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def start(port=4321, **kw):
    s = signin.SignIn("wick", "https://helper.example", **kw)
    return s, dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(s.begin(port)).query))


def back(q, code="code-1"):
    r = helper("https://helper.example/alpaca/return?" + urllib.parse.urlencode({"code": code, "state": q["state"]}))
    assert r["status"] == 302 and r["to"].startswith("http://127.0.0.1:4321/alpaca?")
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r["to"]).query))


def test_it_is_off_until_alpaca_has_given_an_id_and_asks_only_for_practice():
    assert not signin.SignIn().on and signin.CLIENT_ID == signin.HELPER == ""
    with pytest.raises(Refused):
        signin.SignIn().begin(1)
    s, q = start()
    assert q["env"] == "paper" and q["redirect_uri"] == "https://helper.example/alpaca/return" and s.proof not in json.dumps(q)


@needs_node
def test_the_whole_way_in_the_window(tmp_path, monkeypatch):
    kept, al, opened, asked = {}, FakeAlpaca(), [], []
    monkeypatch.setattr(keys, "_store", lambda: type("K", (), {"set_password": lambda s, n, k, v: kept.__setitem__(k, v), "get_password": lambda s, n, k: kept.get(k), "delete_password": lambda s, n, k: kept.pop(k)})())
    al.known = lambda h: h.get("Authorization") == f"Bearer {TOKEN}"
    a = appmod.App(Settings(model="raster"), tmp_path, feeds=World("raster").f, log=lambda s: None, threads=False, make=lambda x, k, s: platforms.PLATFORMS[x](k, s, send=al))

    def send(m, u, h, b=None):
        r = helper(u, m, b.decode())
        asked.append(r)
        return r["status"], r["text"].encode()
    a.signin, a.browse = signin.SignIn("wick", "https://helper.example", send=send), opened.append
    server, url = appmod.serve(a)
    try:
        a.do({"action": "sign_in"})
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(opened[0]).query))
        r = helper("https://helper.example/alpaca/return?" + urllib.parse.urlencode({"code": "code-1", "state": q["state"]}))
        assert r["to"].startswith(url.split("#")[0] + "alpaca?")
        page = urllib.request.urlopen(r["to"], timeout=20).read().decode()
        assert "is connected" in page and TOKEN not in page and a.demo.name == "Alpaca paper"
        assert asked[0]["seen"] == [["https://api.alpaca.markets/oauth/token", {"grant_type": "authorization_code", "code": "code-1", "client_id": "wick", "client_secret": "top-secret", "redirect_uri": "https://helper.example/alpaca/return"}]]
        assert keys.load(keys.DATA) == (signin.SIGNED_IN, TOKEN) and TOKEN not in json.dumps(a.state(), default=str) and "top-secret" not in asked[0]["text"]
        again = urllib.request.urlopen(r["to"], timeout=20).read().decode()
        assert "not started here" in again and len(asked) == 1
    finally:
        server.shutdown()
        a.close()


@needs_node
def test_a_stolen_code_is_worth_nothing():
    s, q = start()
    b = back(q)
    good = {"code": b["code"], "state": b["state"], "ticket": b["ticket"], "proof": s.proof}
    at = "https://helper.example/alpaca/token"
    for bad in ({"proof": "x" * 64}, {"code": "other"}, {"ticket": "1.abc"}, {"state": "x" * 43 + ".4321"}):
        r = helper(at, "POST", json.dumps(good | bad))
        assert r["status"] == 403 and not r["seen"]
    assert helper(at, "POST", json.dumps(good), later=6 * 60000)["status"] == 403
    assert helper(at, "POST", json.dumps(good), bad=True)["status"] == 502
    assert helper(at, "POST", "nonsense")["status"] == 400 and helper(at, "POST", json.dumps(good))["status"] == 200


@needs_node
@pytest.mark.parametrize("state", ["", "x.80", "x" * 43 + ".80", "x" * 43 + ".99999", "x" * 43 + ".4321@evil.example"])
def test_the_helper_sends_nobody_elsewhere(state):
    assert helper("https://helper.example/alpaca/return?" + urllib.parse.urlencode({"code": "c", "state": state}))["status"] == 400


def test_refused_late_and_silent_answers():
    s, q = start()
    with pytest.raises(Refused, match="not started here"):
        s.finish({"state": "other", "code": "c", "ticket": "t"})
    with pytest.raises(Refused, match="did not give access"):
        s.finish({"state": q["state"]})
    t = [0.0]
    s, q = start(clock=lambda: t[0])
    t[0] = 700
    with pytest.raises(Refused, match="too long"):
        s.finish({"state": q["state"], "code": "c", "ticket": "t"})
    s, q = start(send=lambda *a: (502, b"<html>"))
    with pytest.raises(Refused, match="No answer"):
        s.finish({"state": q["state"], "code": "c", "ticket": "t"})
    assert alpaca_head("PK1", "s") == {"APCA-API-KEY-ID": "PK1", "APCA-API-SECRET-KEY": "s"}

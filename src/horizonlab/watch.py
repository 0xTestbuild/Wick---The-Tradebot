"""Live watcher: a local page with the OANDA practice account's prices and trades of the hourly bot, read about once a second.

It can only look. The one function that talks to OANDA sends GET to the practice host and to nothing else, so there is no way to
place, change or close an order from here, and none to a real money account. It uses only Python's own library, so it starts on a
computer where Horizon Lab is not installed:  python3 src/horizonlab/watch.py
"""
from __future__ import annotations

import argparse
import getpass
import http.client
import json
import os
import sys
import threading
import time
import urllib.parse
import webbrowser
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

HOST = "api-fxpractice.oanda.com"
# the same as in adapters/hourly.py, which needs the installed packages. A test compares them
PAIRS = ("EUR_USD", "GBP_USD", "AUD_USD", "NZD_USD", "USD_JPY", "USD_CHF", "USD_CAD")
TAG = "wick-hourly"
BUDGET = Decimal(1000)
NAMES = ("OANDA_SHADOW_TOKEN", "OANDA_PRACTICE_TOKEN")
ENV = Path(__file__).resolve().parents[2] / ".env"
PAGE = Path(__file__).parent / "web" / "watch.html"
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


class Refused(RuntimeError):
    """OANDA answered, but not with data."""


class Reader:
    """Reads over one kept connection, because OANDA limits how many new ones may be opened."""

    def __init__(self, token: str, connect: Callable[[], Any] | None = None):
        self.token, self.connect, self.c = token, connect or self._connect, None

    @staticmethod
    def _connect() -> http.client.HTTPSConnection:
        proxy = urllib.parse.urlsplit(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "")
        if not proxy.hostname:
            return http.client.HTTPSConnection(HOST, timeout=10)
        c = http.client.HTTPSConnection(proxy.hostname, proxy.port, timeout=10)
        c.set_tunnel(HOST, 443)
        return c

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        url = f"/v3{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
        try:
            self.c = self.c or self.connect()
            self.c.request("GET", url, headers={"Authorization": f"Bearer {self.token}", "Accept-Datetime-Format": "RFC3339"})
            r = self.c.getresponse()
            body = r.read()
        except (OSError, http.client.HTTPException):
            self.close()
            raise
        if r.status != 200:
            raise Refused("OANDA did not accept the key. Start again with --new-key." if r.status in (401, 403) else f"OANDA answered with error {r.status}.")
        return json.loads(body)

    def close(self) -> None:
        if self.c:
            self.c.close()
        self.c = None


def when(text: str) -> str:
    return text[:19] + "Z"                                   # OANDA writes nanoseconds, always in UTC


def result(t: dict[str, Any]) -> Decimal:
    return sum((Decimal(t.get(k) or 0) for k in ("realizedPL", "financing", "unrealizedPL")), Decimal(0))


def show(t: dict[str, Any]) -> dict[str, Any]:
    stop = t.get("stopLossOrder") or {}
    return {"id": t["id"], "pair": t["instrument"], "units": t["initialUnits"], "bought_at": when(t["openTime"]), "buy": t["price"], "stop": stop.get("price"), "result": str(result(t)),
            "sold_at": when(t["closeTime"]) if t.get("closeTime") else None, "sell": t.get("averageClosePrice"), "at_stop": stop.get("state") == "FILLED"}


class Watcher:
    def __init__(self, reader: Reader, account: str | None = None, points: int = 180):
        self.r, self.account, self.last, self.minute = reader, account, None, 0
        self.trades: dict[str, dict[str, Any]] = {}
        self.lines: dict[str, deque[float]] = {p: deque(maxlen=points) for p in PAIRS}
        self.state: dict[str, Any] = {"live": False, "text": "Connecting to OANDA"}

    def start(self) -> None:
        if not self.account:
            ids = [a["id"] for a in self.r.get("/accounts")["accounts"]]
            if len(ids) != 1:
                raise Refused(f"This key reaches {len(ids)} accounts. Write the one to watch into .env as OANDA_SHADOW_ACCOUNT_ID.")
            self.account = ids[0]
        for p in PAIRS:                                      # the last hours, so that the lines do not start empty
            if not self.lines[p]:
                self.lines[p].extend(float(c["mid"]["c"]) for c in self.r.get(f"/instruments/{p}/candles", price="M", granularity="M1", count=self.lines[p].maxlen)["candles"])

    def all_trades(self) -> None:
        """Every trade of the account. Read again only after something happened on it."""
        got: dict[str, dict[str, Any]] = {}
        while True:
            more = {"beforeID": min(got, key=int)} if got else {}
            page = [t for t in self.r.get(f"/accounts/{self.account}/trades", state="ALL", count=500, **more)["trades"] if t["id"] not in got]
            got.update({t["id"]: t for t in page})
            if len(page) < 499:
                break
        self.trades = got

    def look(self) -> None:
        acc = f"/accounts/{self.account}"
        s = self.r.get(f"{acc}/summary")["account"]
        if s["lastTransactionID"] != self.last:
            self.all_trades()
            self.last = s["lastTransactionID"]
        elif int(s["openTradeCount"]):
            self.trades.update({t["id"]: t for t in self.r.get(f"{acc}/openTrades")["trades"]})
        prices, minute = [], int(time.time() // 60)
        for q in self.r.get(f"{acc}/pricing", instruments=",".join(PAIRS))["prices"]:
            bid, ask, line = q["bids"][0]["price"], q["asks"][0]["price"], self.lines[q["instrument"]]
            open_ = q.get("tradeable", True)
            mid = (float(bid) + float(ask)) / 2
            if open_ and line and minute == self.minute:
                line[-1] = mid                               # one point for each minute, the last one moves
            elif open_:
                line.append(mid)
            prices.append({"pair": q["instrument"], "bid": bid, "ask": ask, "at": when(q["time"]), "open": open_, "line": list(line)})
        self.minute = minute
        prices.sort(key=lambda q: PAIRS.index(q["pair"]))
        ours = sorted((t for t in self.trades.values() if (t.get("clientExtensions") or {}).get("tag") == TAG), key=lambda t: -int(t["id"]))
        total, start = sum(map(result, ours), Decimal(0)), BUDGET * len(PAIRS)
        self.state = {"live": True, "read_at": time.time(), "start": str(start), "value": str(start + total), "result": str(total), "prices": prices,
                      "open": [show(t) for t in ours if t["state"] == "OPEN"], "closed": [show(t) for t in ours if t["state"] != "OPEN"], "other": sum(t["state"] == "OPEN" for t in self.trades.values()) - sum(t["state"] == "OPEN" for t in ours)}

    def problem(self, text: str) -> None:
        self.state = {**self.state, "live": False, "text": text}      # the last figures stay, marked as not live

    def run(self, every: float = 1.0, stop: threading.Event | None = None) -> None:
        stop, wait, ready = stop or threading.Event(), every, False
        while not stop.is_set():
            began = time.monotonic()
            try:
                if not ready:
                    self.start()
                    ready = True
                self.look()
                wait = every
            except Refused as e:
                self.problem(str(e))
                wait = 15
            except (OSError, http.client.HTTPException, ValueError):
                self.problem("No answer from OANDA. Trying again.")
                wait = min(wait * 2, 15)
            except Exception as e:                           # noqa: BLE001  an answer in an unknown form must not leave a page that looks live
                self.problem(f"OANDA's answer could not be read ({type(e).__name__}). Trying again.")
                wait = 15
            stop.wait(max(0.2, wait - (time.monotonic() - began)))


def server(w: Watcher, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def do_GET(self) -> None:
            code, body, kind = 404, b"{}", "application/json"
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("localhost", "127.0.0.1"):
                code = 403                                   # a web page elsewhere must not read this one under a name of its own
            elif self.path == "/":
                code, body, kind = 200, PAGE.read_bytes(), "text/html"
            elif self.path == "/state":
                s = w.state
                code, body = 200, json.dumps({**s, "age": round(time.time() - s["read_at"], 1) if "read_at" in s else None}).encode()
            self.send_response(code)
            for k, v in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store", "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

    s = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    s.daemon_threads = True
    return s


def read_env(path: Path) -> dict[str, str]:
    lines = path.read_text().splitlines() if path.exists() else []
    pairs = (x.split("=", 1) for x in lines if "=" in x and not x.lstrip().startswith("#"))
    return {k.replace("export ", "").strip(): v.strip().strip("'\"") for k, v in pairs}


def save_key(path: Path, token: str) -> None:
    """Writes the key into .env, readable for this user only, and leaves every other line as it is."""
    lines = [x for x in (path.read_text().splitlines() if path.exists() else []) if x.split("=", 1)[0].strip() != NAMES[0]]
    tmp = path.with_name(".env.new")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write("\n".join([*lines, f"{NAMES[0]}={token}"]) + "\n")
    os.replace(tmp, path)


def find_key(path: Path, ask: bool) -> str | None:
    env = {**read_env(path), **{k: v for k, v in os.environ.items() if v}}
    token = None if ask else next((env[n] for n in NAMES if env.get(n)), None)
    if token or not sys.stdin.isatty():
        return token
    print("Paste the key of your OANDA practice account and press Return. Nothing shows while you paste.\nIt is stored only on this computer, in the file .env, and is used only to read.")
    token = getpass.getpass("Key: ").strip()
    if token:
        save_key(path, token)
    return token or None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="watch", description="Live page with the practice account's prices and trades. Reads only.")
    p.add_argument("--port", type=int, default=8602)
    p.add_argument("--every", type=float, default=1.0, help="seconds between two looks (default 1)")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--new-key", action="store_true", help="ask for the key again")
    a = p.parse_args(argv)
    token = find_key(ENV, a.new_key)
    if not token:
        print("UNVERIFIED: no key for the OANDA practice account on this computer. Start it in a Terminal window to enter one.")
        return 2
    env = {**read_env(ENV), **os.environ}
    w = Watcher(Reader(token), env.get("OANDA_SHADOW_ACCOUNT_ID") or env.get("OANDA_PRACTICE_ACCOUNT_ID") or None)
    try:
        s = server(w, a.port)
    except OSError:
        print(f"Port {a.port} is in use. The watcher may already be running: http://localhost:{a.port}/")
        return 2
    threading.Thread(target=w.run, args=(max(0.5, a.every),), daemon=True).start()
    print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC  Live watcher: http://localhost:{a.port}/   It only reads. Stop it with Control C.", flush=True)
    if not a.no_browser:
        webbrowser.open(f"http://localhost:{a.port}/")
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Wick's own AI: an open model on the seller's computer that writes the second opinions for the owners of Wick Plus.

    python wick/ai/server.py --model qwen3.5:9b        serve on this computer only, http://127.0.0.1:8610
    python wick/ai/server.py --off 0011223344556677    a Wick Plus code that was refunded or shared: stop serving it
    python wick/ai/server.py --use                     how much it is used

It listens on this computer alone. To let customers in, a tunnel is put in front of it, see wick/ai/README.md. The model runs in Ollama.
What it keeps: a code's number, the day it was first used, how often it asked, and finished answers. No name, no address of a caller, no
trade. It takes only questions of one fixed shape, so there is nothing to talk it into.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "companion")]

from wick_companion import opinion, plus  # noqa: E402
from wick_companion.bots import BOTS  # noqa: E402
from wick_companion.desk import Refused  # noqa: E402

OLLAMA = "http://127.0.0.1:11434"
PORT, QUEUE, A_DAY, CODES = 8610, 12, 150, 12       # different questions that may wait, questions for one code in a day, codes in one sign-in
PATIENCE = 75                                       # seconds, less than the app and a tunnel wait

SYSTEM = """You are the second opinion inside Wick, a program that trades by fixed rules. A rule has looked at a market. You look at the same figures once more and say in plain words whether they speak for buying now or against it.

You get the rule, the figures, and a note on when this rule usually works and when it usually fails. Compare the figures with the note:
- agree: the figures match the situation in which the rule usually works.
- doubt: the figures match the situation in which it usually fails.
- unclear: some figures match one and some the other.
- If the rules say do not buy, agree means that the figures explain why.

How to write:
- For a person who is new to trading. Short everyday words, whole sentences, at most two in each part. No headings, no lists.
- Use only the figures you are given, written as they are given. Never add a price, a date, news, a probability or any other number.
- You know nothing about the owner. Never tell them to buy or sell, never promise anything, never predict.

Answer as JSON with reason (which figures speak for or against, and why), watch (one sentence: which of these figures would change your view, and how), view (agree, doubt or unclear)."""
DIP = "It buys a short fall and hopes for a bounce. It usually works when the fall is short and the market has been rising for long: price above the average of 200 bars and both longer changes up. It usually fails in a long decline: price below both averages and the longer changes down."
RISE = "It buys strength. A price at or near its highest price is what it waits for and is no warning. It usually works when the longer changes are up too and the last bar was normal. It usually fails after one huge jump, when the last bar moved many times the average move, and when the longer changes point down."
NOTES = {"rsi2": DIP, "connors": DIP, "ibs": DIP, "simple": RISE, "break55": RISE,
         "momentum": "It buys when the price is higher than some days ago and above its long average. It usually works when the longer changes are up and the price is clearly above both averages. It usually fails in a flat market, when the price is close to its averages and the longer changes are down or point in different directions."}


def note(q: dict[str, Any]) -> str:
    b = BOTS[q["bot"]].at(q["symbol"])
    return "\nNote on this rule: " + NOTES[q["rule"] or b.rule]


SCHEMA = {"type": "object", "properties": {"reason": {"type": "string", "maxLength": 420}, "watch": {"type": "string", "maxLength": 260}, "view": {"type": "string", "enum": list(opinion.VIEWS)}}, "required": ["reason", "watch", "view"]}


def model(name: str, text: str, turn: int = 0, wait: float = PATIENCE, at: str = OLLAMA) -> Any:
    """One answer of the model in Ollama. turn 0 is the calm first try, later ones vary a little."""
    m = {"model": name, "stream": False, "think": False, "keep_alive": -1, "format": SCHEMA, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
         "options": {"temperature": 0.4 * turn, "seed": turn, "num_ctx": 4096, "num_predict": 320}}
    r = urllib.request.Request(at + "/api/chat", json.dumps(m).encode(), {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=wait) as a:
        return json.loads(json.loads(a.read(1_000_000))["message"]["content"])


class Busy(RuntimeError):
    pass


class Denied(RuntimeError):
    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code = code


class Desk:
    """Who may ask, and the answers. One question at a time goes to the model."""

    def __init__(self, file: Path | str, name: str, think: Callable[..., Any] = model, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc), public: bytes | None = None):
        self.name, self.think, self.now, self.public = name, think, now, public
        self.db = sqlite3.connect(file, check_same_thread=False, isolation_level=None)
        self.db.executescript("""PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS codes(number TEXT PRIMARY KEY, days INTEGER, first TEXT, off INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS uses(number TEXT, day TEXT, n INTEGER, PRIMARY KEY(number, day));
            CREATE TABLE IF NOT EXISTS answers(key TEXT PRIMARY KEY, at TEXT, seconds REAL, body TEXT);""")
        self.lock, self.one, self.writing = threading.Lock(), threading.Lock(), dict[str, threading.Event]()

    def sign_in(self, head: str) -> str:
        """Wick Plus is the account: a signed code opens it for its days, counted from the first time it is seen here."""
        kind, _, rest = head.partition(" ")
        parts = rest.split()
        if kind != "Wick-Plus" or not 1 <= len(parts) <= CODES:
            raise Denied(401, "No Wick Plus code")
        try:
            read = [plus.read(c, self.public) for c in parts]
        except Refused as e:
            raise Denied(401, str(e)) from None
        now, good = self.now(), []
        with self.lock:
            for number, days in read:
                self.db.execute("INSERT OR IGNORE INTO codes(number, days, first) VALUES(?,?,?)", (number, days, now.isoformat(timespec="seconds")))
                first, off = self.db.execute("SELECT first, off FROM codes WHERE number=?", (number,)).fetchone()
                if not off:
                    good.append({"number": number, "days": days, "at": first})
            if not good:
                raise Denied(401, "This code is switched off")
            end = plus.end(sorted(good, key=lambda c: c["at"]))
            if end is None or now >= end:
                raise Denied(402, "Wick Plus has ended")
            number = good[-1]["number"]
            self.db.execute("INSERT INTO uses VALUES(?,?,1) ON CONFLICT DO UPDATE SET n=n+1", (number, f"{now:%Y-%m-%d}"))
            if self.db.execute("SELECT n FROM uses WHERE number=? AND day=?", (number, f"{now:%Y-%m-%d}")).fetchone()[0] > A_DAY:
                raise Denied(429, "Enough for today")
        return number

    def opinion(self, question: Any) -> dict[str, Any]:
        q = opinion.checked(question)
        text = opinion.words(q)
        asked = text + note(q)
        key = hashlib.sha256((self.name + SYSTEM + asked + q["bar"]).encode()).hexdigest()
        if a := self._kept(key):
            return a
        with self.lock:
            here, mine = self.writing.get(key), threading.Event()
            if here is None:
                if len(self.writing) >= QUEUE:
                    raise Busy
                self.writing[key] = mine
        if here is not None:                            # somebody else asked the same a moment ago
            here.wait(PATIENCE)
            if a := self._kept(key):
                return a
            raise Busy
        try:
            return self._write(key, asked, text)
        finally:
            with self.lock:
                del self.writing[key]
            mine.set()

    def _write(self, key: str, asked: str, text: str) -> dict[str, Any]:
        end = time.monotonic() + PATIENCE
        if not self.one.acquire(timeout=PATIENCE / 2):
            raise Busy
        try:
            t = time.monotonic()
            for turn in range(3):
                left = end - time.monotonic()
                if left < 5:
                    break
                try:
                    out: dict[str, Any] = {**opinion.answer(self.think(self.name, asked, turn, left), text), "model": self.name}
                except (ValueError, KeyError, TypeError):
                    continue                            # an invented number, a promise or a broken answer never leaves
                with self.lock:
                    self.db.execute("INSERT OR REPLACE INTO answers VALUES(?,?,?,?)", (key, self.now().isoformat(timespec="seconds"), time.monotonic() - t, json.dumps(out)))
                return out
            raise Busy
        finally:
            self.one.release()

    def _kept(self, key: str) -> dict[str, Any] | None:
        with self.lock:
            r = self.db.execute("SELECT body FROM answers WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else None

    def off(self, number: str) -> bool:
        with self.lock:
            self.db.execute("INSERT INTO codes(number, days, first, off) VALUES(?,0,?,1) ON CONFLICT DO UPDATE SET off=1", (number, self.now().isoformat(timespec="seconds")))
        return True

    def use(self) -> dict[str, Any]:
        one = lambda q: self.db.execute(q).fetchone()  # noqa: E731
        with self.lock:
            return {"codes seen": one("SELECT COUNT(*) FROM codes")[0], "questions": one("SELECT COALESCE(SUM(n),0) FROM uses")[0], "answers written": one("SELECT COUNT(*) FROM answers")[0],
                    "seconds for one answer": round(one("SELECT COALESCE(AVG(seconds),0) FROM answers")[0], 1)}


def serve(desk: Desk, port: int = PORT) -> ThreadingHTTPServer:
    class H(BaseHTTPRequestHandler):
        timeout = 20                                    # for a caller that sends nothing
        server_version, sys_version = "Wick", ""

        def log_message(self, *a: Any) -> None:
            pass

        def reply(self, code: int, m: dict[str, Any]) -> None:
            body = json.dumps(m).encode()
            self.send_response(code)
            for k, v in {"Content-Type": "application/json", "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self.reply(*((200, {"wick": "ai", "model": desk.name}) if self.path == "/health" else (404, {})))

        def do_POST(self) -> None:
            try:
                n = int(self.headers.get("Content-Length", 0))
                if self.path != "/opinion" or not 0 < n <= 4096:
                    self.close_connection = True
                    self.reply(404, {})
                    return
                body = self.rfile.read(n)
                desk.sign_in(self.headers.get("Authorization", "")[:4096])
                self.reply(200, desk.opinion(json.loads(body)))
            except Denied as e:
                self.reply(e.code, {"error": str(e)})
            except ValueError:
                self.reply(400, {"error": "Unknown question"})
            except Busy:
                self.reply(503, {"error": "Busy"})
            except OSError as e:                        # Ollama is not running, or the caller has gone
                print("No answer from the model:", type(e).__name__, flush=True)
                try:
                    self.reply(502, {"error": "The model does not answer"})
                except OSError:
                    pass

    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    s.daemon_threads = True
    return s


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Wick's own AI")
    p.add_argument("--model", default="qwen3.5:9b", help="an open model in Ollama")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--data", type=Path, default=Path.home() / ".wick-ai")
    p.add_argument("--off", metavar="NUMBER", help="stop serving this code number")
    p.add_argument("--use", action="store_true", help="print how much it is used")
    a = p.parse_args(argv)
    a.data.mkdir(parents=True, exist_ok=True, mode=0o700)
    d = Desk(a.data / "ai.sqlite", a.model)
    if a.off:
        d.off(a.off)
        print(f"{a.off} is not served any more")
        return 0
    if a.use:
        print("\n".join(f"{k}: {v}" for k, v in d.use().items()))
        return 0
    s = serve(d, a.port)
    print(f"Wick's AI ({a.model}) answers at http://127.0.0.1:{s.server_port}, on this computer only. Ctrl+C ends it.", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

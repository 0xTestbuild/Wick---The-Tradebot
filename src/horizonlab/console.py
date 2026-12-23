"""The control page of a running bot: one process runs the bot and serves a page that shows it live and holds the owner's buttons.

It is separate from the read only dashboard, which still can never send an order. Only paper, shadow and practice runs exist
here; there is no way to live money. The page is served on this computer only, unless --lan is given, and every request needs
the key that is part of the printed link.
"""
from __future__ import annotations

import hmac
import json
import queue
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .config import Mode
from .control import DEMO_LIFE_S, Control
from .realmarket import RealMarket
from .util import dumps

WEB = Path(__file__).parent / "web"
FILES = {"/": ("console.html", "text/html"), "/panel.js": ("panel.js", "text/javascript"), "/panel.css": ("panel.css", "text/css")}
CSP = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


class Desk:
    """Carries button presses from the web server's threads to the one thread that owns the engine and the database."""

    def __init__(self) -> None:
        self.presses: queue.Queue[tuple[str, str, str, dict[str, Any], threading.Event]] = queue.Queue()
        self.control: Control | None = None
        self.text = dumps({"starting": True})

    def publish(self, state: dict[str, Any]) -> None:
        self.text = dumps(state | {"published": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")})

    def press(self, cid: str, name: str, arg: str, wait_s: float = 60) -> dict[str, Any]:
        if self.control is None:
            return {"ok": False, "text": "The bot is still starting."}
        if name == "pause":
            self.control.pause_flag = True                                  # at once, also in the middle of a round
        out, done = {}, threading.Event()
        self.presses.put((cid, name, arg, out, done))
        if not done.wait(wait_s):
            return {"ok": False, "unknown": True, "text": "No answer from the bot yet. The press may still be carried out. Look at the state before you press again."}
        return out

    def serve_presses(self, seconds: float, publish: Callable[[], None]) -> None:
        """Wait, and carry out presses as they come."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0 and not (self.control and self.control.stop_requested):
            try:
                cid, name, arg, out, done = self.presses.get(timeout=left)
            except queue.Empty:
                return
            try:
                out.update(self.control.command(cid, name, arg) if self.control else {"ok": False, "text": "The bot is not running."})
                publish()
            except Exception as e:                                          # noqa: BLE001  the page is told, then the bot stops as it would without a page
                out.update({"ok": False, "text": f"The bot met a problem: {type(e).__name__}."})
                raise
            finally:
                done.set()


def server(desk: Desk, key: str, address: str, port: int, market: RealMarket | None = None) -> ThreadingHTTPServer:
    market = market or RealMarket()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def answer(self, code: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(code)
            for k, v in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store", "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
                         "Referrer-Policy": "no-referrer"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self) -> bool:
            if hmac.compare_digest(self.headers.get("X-Wick-Key", "").encode(), key.encode()):
                return True
            self.answer(403, b'{"ok":false,"text":"Open the full link that the bot printed when it started."}')
            return False

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in FILES:
                self.answer(200, (WEB / FILES[path][0]).read_bytes(), FILES[path][1])
            elif path == "/api/state":
                if self.allowed():
                    self.answer(200, desk.text.encode())
            elif path == "/api/market":
                if self.allowed():
                    self.answer(200, dumps(market.read()).encode())
            else:
                self.answer(404, b"{}")

        def do_POST(self) -> None:
            if self.path != "/api/command":
                return self.answer(404, b"{}")
            if not self.allowed():
                return None
            try:
                n = int(self.headers.get("Content-Length", ""))
                if not 0 < n <= 4096:
                    raise ValueError
                d = json.loads(self.rfile.read(n))
                cid, name, arg = d["press"], d["name"], d.get("arg", "")
                if not all(isinstance(x, str) for x in (cid, name, arg)) or not 8 <= len(cid) <= 80:
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self.answer(400, b'{"ok":false,"text":"This request was not understood."}')
            return self.answer(200, dumps(desk.press(cid, name, arg)).encode())

    s = ThreadingHTTPServer((address, port), Handler)
    s.daemon_threads = True
    return s


def run_practice(desk: Desk, sim: Any, pace_s: float = 0.4) -> None:
    desk.control = sim.control
    show = lambda: desk.publish(sim.state())                               # noqa: E731
    while not sim.control.stop_requested:
        sim.step()
        show()
        desk.serve_presses(pace_s, show)


def run_bot(desk: Desk, runner: Any, hours: float, poll_s: float = 5) -> dict[str, Any]:
    """The paper or shadow runner as it is, with the owner's controls between the strategy and the order."""
    if runner.mode not in (Mode.PAPER, Mode.SHADOW):
        raise ValueError("the control page works with paper and shadow runs only")
    until = runner.clock.now() + timedelta(hours=hours)
    control = Control(runner.start(until), start_auto=True, life_s=DEMO_LIFE_S)               # demo money only, so nothing waits for an approval unless the owner asks for it
    why = f"the requested {hours:g} hours are over"
    show = lambda: desk.publish(control.state() | {"venue": runner.venue.name})      # noqa: E731
    try:
        desk.control = control
        show()
        while runner.clock.now() < until and not control.stop_requested:
            with control.lock:
                runner.cycle()
                control.expire()
            show()
            desk.serve_presses(poll_s, show)
        if control.stop_requested:
            why = "stopped with the button on the control page"
    except KeyboardInterrupt:
        why = "stopped by the operator"
    finally:
        desk.control = None
        runner.stop(why)
    return runner.report()


def open_console(run: Callable[[Desk], Any], port: int, lan: bool, key: str | None = None, log: Callable[[str], None] = print) -> Any:
    desk, key = Desk(), key or secrets.token_urlsafe(18)
    s = server(desk, key, "0.0.0.0" if lan else "127.0.0.1", port)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    log(f"Control page: http://localhost:{s.server_port}/#{key}")
    if lan:
        log(f"From a phone in the same network: http://<the address of this computer>:{s.server_port}/#{key}  Anyone in this network who has the link can press the buttons. The connection is not encrypted.")
    try:
        return run(desk)
    finally:
        s.shutdown()
        s.server_close()

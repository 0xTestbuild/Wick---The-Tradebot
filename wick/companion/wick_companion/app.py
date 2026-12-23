"""The companion's window: a page on this computer only, and the loop that connects robot, prices and account."""
from __future__ import annotations

import json
import re
import secrets
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime
from decimal import InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, keys, live
from .bots import BOTS, NAMES
from .bridge import AUTO_PHRASE, Bridge
from .desk import D, LiveRefused, Refused, money, num
from .exchange import EXCHANGES, Binance
from .feeds import SOURCES, Feeds
from .link import candidates, probe
from .practice import PracticeDesk, describe
from .risk import DEFAULT, LEVELS

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}


def only_one(data: Path) -> Any:
    """An open lock file, or None when a companion already works with these records."""
    data.mkdir(parents=True, exist_ok=True)
    f = open(data / "running.lock", "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


class App:
    def __init__(self, settings: Any, data: Path, *, feeds: Feeds | None = None, port: str | None = None, log: Any = print, make: Any = lambda x, key, secret: EXCHANGES[x](key, secret), threads: bool = True):
        self.settings, self.data, self.port, self.lock = settings, data, port, threading.RLock()
        self.feeds = feeds or Feeds(lambda: keys.load(keys.DATA))
        self.events: list[dict[str, str]] = []
        self.print, self.make, self.threads = log, make, threads
        self.link: Any = None
        self.robot = "No robot connected"
        self.model_seen: str | None = None
        self.bot = BOTS.get(settings.v.get("model", ""), BOTS["keycap"])
        self.practice = self._practice()
        self.rehearsal: live.Rehearsal | None = None
        self.live: live.Live | None = None
        self.first: live.FirstTrade | None = None
        self.bridge = Bridge(self.practice, lambda m: self.link.send(m) if self.link else None, model=settings.v.get("model"), level=settings.v.get("level", 4),
                             quiet=settings.v.get("quiet", False), streaming=settings.v.get("streaming", False), save=settings.save, log=self.log)
        self._open_live()
        if self.live and settings.v.get("account") == "live":
            self.bridge.use(self.live)
        self._mode()
        self.bridge.reconcile()
        self.feeds.watch(self.bot.symbols, self.bot.size == "4h")
        self.stop = threading.Event()

    def log(self, text: str) -> None:
        self.print(text)
        self.events = [{"at": datetime.now().astimezone().isoformat(timespec="seconds"), "text": text}, *self.events[:99]]

    # --- accounts ---
    def _practice(self) -> PracticeDesk:
        v = self.settings.v
        return PracticeDesk(self.data / "practice" / self.bot.key, self.bot, self.feeds, budget=D(v.get("budget", 1000)), risk=v.get("risk", DEFAULT), ai_veto=v.get("ai_veto", False))

    def use(self, desk: PracticeDesk) -> None:
        """Change the account that the robot and the buttons work with. New entries are paused by the change."""
        b = self.bridge
        b.pause("ACCOUNT CHANGED")
        b.working = b.pinned = None
        b.used, b.view, b.editing = {}, 0, None
        b.use(desk)
        self._mode()
        b.reconcile()
        b.status()
        b.show(force=True)

    def _tag(self, key: str | None = None) -> str:
        """The name under which the owner's choice is remembered: for each bot, and separately for real money."""
        return ("live:" if self.bridge.desk is self.live and self.live else "") + (key or self.bot.key)

    def _mode(self) -> None:
        """Follow the choice that the owner made for this bot and this account. The rehearsal always starts with asking first."""
        self.bridge.set_auto(self.bridge.desk is not self.rehearsal and self._tag() in self.settings.v.get("auto", []), AUTO_PHRASE)

    def _keep_going(self) -> None:
        """Trade for me goes on by itself after a start, a change of account or a lost cable. Only the owner's own pause stops it."""
        b = self.bridge
        if b.auto and b.paused and not b.checking and not self.settings.v.get("held", False) and (b.why in ("START", "ACCOUNT CHANGED", "BOT CHANGED") or (b.why == "USB LOST" and (b.linked or self.model_seen is None))):
            b.resume(app=True)

    def desks(self) -> list[PracticeDesk]:
        return [d for d in (self.practice, self.rehearsal, self.live) if d]

    def idle(self) -> bool:
        """No order on its way in any account."""
        return all(not d.db.execute("SELECT 1 FROM intents WHERE state IN ('PENDING','PARTIAL','UNKNOWN')").fetchone() for d in self.desks())

    # --- real money ---
    def _place(self) -> str:
        x = self.settings.v.get("exchange", "")
        return x if x in EXCHANGES else ""

    def _exchange(self) -> Binance | None:
        x = self._place()
        k = keys.load(x) if x else None
        return self.make(x, *k) if k else None

    def _open_live(self) -> None:
        """Real holdings are watched from the first second, also when the activation has ended or practice is on the screen."""
        x, bot = self._place(), live.fits(self.bot)
        if not x or not bot:
            return
        home = self.data / "live" / x / bot.key
        a = live.Live.remembered(home)
        if a and live.proven(home, x) and (e := self._exchange()):
            self.live = live.Live(home, bot, self.feeds, e, a, start=self.threads, risk=self.settings.v.get("risk", DEFAULT), ai_veto=self.settings.v.get("ai_veto", False))

    def _live_state(self) -> dict[str, Any]:
        x, f, d = self._place(), self.first, self.live
        folder = self.data / "live" / x
        done = json.loads((folder / "first-trade.json").read_text()) if x and (folder / "first-trade.json").exists() else None
        return {"exchanges": [{"key": e.key, "name": e.name, "where": e.where, "fees": e.fees, "keys_url": e.keys_url, "fees_url": e.fees_url, "quote": e.QUOTE} for e in EXCHANGES.values()],
                "exchange": x, "fits": live.fits(self.bot) is not None, "first": done, "trying": {"lines": f.lines, "over": f.over, "good": f.good} if f else None,
                "on": bool(d), "limits": {**{k: str(v) for k, v in asdict(d.activation.limits).items()}, "until": d.activation.until.isoformat(), "over": self.feeds.now() >= d.activation.until} if d else None,
                "held": len(d.held()) if d else 0, "problem": d.broker.problem if d else "", "missing": [s for s in d.held() if d.missing(s)] if d else [],
                "guarded": [s for s in d.held() if d.guarded(s)] if d else []}

    def _connect(self, m: dict[str, Any]) -> str:
        x = str(m.get("exchange"))
        if x not in EXCHANGES:
            raise ValueError("Choose an exchange")
        if self.live and self.live.held():
            raise Refused("Sell what the bot holds with real money first")
        key, secret = str(m.get("key", "")).strip(), str(m.get("secret", "")).strip()
        keys.save(x, key, secret)
        self._close_live()
        self.settings.save("exchange", x)
        self.first = None
        self._open_live()
        return "Saved in your computer's own key store."

    def _try_first(self, m: dict[str, Any]) -> str:
        if m.get("yes") is not True:
            raise ValueError("Hold the button to start")
        if self.first and not self.first.over:
            raise Refused("It is already running")
        if (e := self._exchange()) is None:
            raise Refused("Connect your account first")
        self.first = live.FirstTrade(self.data / "live" / e.key, e)
        threading.Thread(target=self.first.run, daemon=True, name="first trade").start()
        self.log(f"First real trade at {e.name} started by the owner")
        return ""

    def _start_live(self, m: dict[str, Any]) -> str:
        a = live.Activation.make(live.Limits.read(m), m.get("yes"), self.feeds.now(), hours=24 * live.DAYS)
        x, bot = self._place(), live.fits(self.bot)
        if bot is None:
            raise Refused(f"{self.bot.name}'s markets can't be traded with real money yet")
        home = self.data / "live" / x / bot.key
        if not x or not live.proven(home, x):
            raise Refused("Make the first small trade first")
        if self.live:
            live.Live.remember(home, a)
            self.live._activate(a)
        else:
            live.Live.remember(home, a)
            self._open_live()
            if self.live is None:
                raise Refused("The key is missing. Connect your account again")
        self._account("live")
        self.log(f"Real money switched on at {self.live.name}, up to {a.limits.total} dollars")
        return "Real money is on, within your limits."

    def _account(self, to: str) -> None:
        d = {"practice": self.practice, "rehearsal": self.rehearsal, "live": self.live}.get(to)
        if d is None:
            raise Refused("Start it first")
        self.settings.save("account", "live" if to == "live" else "practice")
        self.use(d)

    def _close_live(self) -> None:
        if self.live:
            if self.bridge.desk is self.live:
                self._account("practice")
            self.live.close()
            self.live = None

    # --- what the page asks for ---
    def state(self) -> dict[str, Any]:
        b, d = self.bridge, self.bridge.desk
        hide, reh = b.streaming, self.rehearsal
        o = b.offer
        out: dict[str, Any] = {
            "version": __version__, "account": "rehearsal" if d is reh and reh else "live" if d is self.live and d else "practice", "live": self._live_state(), "account_name": d.name,
            "bot": {**asdict(self.bot)}, "bots": [{"key": x.key, "name": x.name, "line": x.line, "accent": x.accent, "symbols": x.symbols, "rule_text": x.rule_text, "week": x.week, "tested": x.tested, "auto": self._tag(x.key) in self.settings.v.get("auto", [])} for x in BOTS.values()], "names": NAMES,
            "paused": b.paused, "pause_why": b.why, "checking": b.checking, "auto": b.auto, "streaming": hide, "level": b.level, "quiet": b.quiet,
            "robot": {"text": self.robot, "linked": b.linked, "shell": self.model_seen},
            "risk": d.risk, "levels": {k: {"name": v.name, "text": v.text, "risk": float(v.risk), "position": float(v.position), "daily": float(v.daily), "fall": float(v.fall)} for k, v in LEVELS.items()},
            "ai_veto": d.ai_veto, "halt": d.halt(), "fallen": bool(d.get("fallen")), "sources": SOURCES, "stock_key": self.settings.v.get("stock_key", False), "problems": self.feeds.problem,
            "markets": [describe(d, s) for s in d.bot.symbols],
            "live_max": [str(live.MAX_ORDER), str(live.MAX_DAY), str(live.MAX_TOTAL)],
            "activation": {**{k: str(v) for k, v in asdict(reh.activation.limits).items()}, "until": reh.activation.until.isoformat()} if reh else None,
        }
        if hide:                                    # nothing about money leaves for the page while the owner is on camera
            return {**out, "markets": [{k: m[k] for k in ("symbol", "kind", "source", "problem", "price", "at", "age", "chart", "change") if k in m} for m in out["markets"]], "activation": None}
        eq = d.equity()
        out |= {
            "budget": str(d.budget), "cash": str(d.balance()), "value": str(eq) if eq is not None else None,
            "plans": [{"symbol": p.symbol, "ready": p.ready, "headline": p.headline, "lines": p.lines} for p in d.plans()],
            "holdings": [{"symbol": h.symbol, "qty": num(h.qty), "entry": money(h.entry), "estimate": str(h.estimate), "due": h.due, "first_due": h.first_due, "extended": h.why, "stop": money(d.stop_price(h.symbol)),
                          "why": d.entry(h.symbol)[1].get("why", "")} for h in d.holdings()],
            "orders": [dict(r) for r in d.db.execute("SELECT i.intent, i.side, i.symbol, i.qty, i.filled, i.state, i.reason, r.at, r.body FROM intents i LEFT JOIN reasons r ON r.intent=i.intent ORDER BY i.rowid DESC LIMIT 60")],
            "finished": d.finished(), "values": [[r[0], float(r[1])] for r in d.db.execute("SELECT at, usd FROM value ORDER BY at DESC LIMIT 1000")][::-1],
            "offer": {**{k: v for k, v in o[2].items()}, "left": max(0, round(o[3] - b.clock())), "why": (o[1].ref or {}).get("why", ""), "text": (o[1].ref or {}).get("text", ""), "ai": (o[1].ref or {}).get("ai"),
                      "stop": money(o[1].price - D(str(o[1].ref["stop"]))) if o[1].opens else None, "digest": self._digest(o[2]), "opens": o[1].opens} if o else None,
            "events": self.events,
        }
        return out

    @staticmethod
    def _digest(p: dict) -> str:
        from . import wick_proto
        return wick_proto.digest(p)

    # --- what the page may do ---
    def do(self, m: dict[str, Any]) -> str:
        """One action. Returns a sentence for the owner, or raises Refused or ValueError with one."""
        b, d, a = self.bridge, self.bridge.desk, m.get("action")
        locked = b.streaming and a not in ("pause", "streaming", "quit")
        if locked:
            raise Refused("Streaming mode is on. Leave it first.")
        if a == "pause":
            b.pause("APP")
            self.settings.save("held", True)            # the owner's own pause also outlives a restart
        elif a == "resume":
            if self.model_seen and not b.linked:
                raise Refused("The robot was unplugged. Plug it in, or choose Use without robot.")
            b.resume(app=True)
            if b.paused:
                raise Refused("Still checking orders. Try again in a moment.")
            self.settings.save("held", False)
        elif a == "without_robot":
            self.model_seen = None
        elif a == "look":
            s = str(m.get("symbol"))
            p = next((p for p in d.plans() if p.symbol == s), None)
            if p is None:
                raise Refused("Unknown market")
            self._show(d.own_pick(s) if m.get("own") else d.offer(p))
        elif a == "sell":
            h = next((h for h in d.holdings() if h.symbol == m.get("symbol")), None)
            o = d.exit_offer(h) if h else None
            if o is None:
                raise Refused(d.feeds.why_not(str(m.get("symbol"))) or "This can't be sold right now")
            self._show(o)
        elif a == "cancel":
            b.turn(0)
        elif a == "approve":
            before = len(b.used)
            b.approve(m.get("id"), m.get("digest"))
            if len(b.used) == before and m.get("id") not in b.used:
                raise Refused(" ".join((b.pinned or {}).get("lines", ["Not sent"])))
            return "Order sent. The account changes when the broker reports the fill."
        elif a == "auto":
            on = m.get("on") is True
            if d is self.rehearsal:
                b.set_auto(on, AUTO_PHRASE)
            else:                                       # one press, remembered for this bot and this account
                self.settings.save("auto", sorted({k for k in self.settings.v.get("auto", []) if k != self._tag()} | ({self._tag()} if on else set())))
                self._mode()
            if on:
                self.settings.save("held", False)
                if not b.checking and not (self.model_seen and not b.linked):
                    b.resume(app=True)
            self._drop_offer()
            b.status()
            self.log(f"{self.bot.name} " + (("buys by itself, " + ("real money" if d is self.live else "simulated money")) if b.auto else "asks before each purchase"))
        elif a == "risk":
            if m.get("level") not in LEVELS:
                raise ValueError("Unknown level")
            for x in self.desks():
                x.risk = m["level"]
            self._drop_offer()
            self.settings.save("risk", m["level"])
            self.log(f"Risk level: {LEVELS[m['level']].name}")
        elif a == "ai_veto":
            for x in self.desks():
                x.ai_veto = bool(m.get("on"))
            self._drop_offer()
            self.settings.save("ai_veto", bool(m.get("on")))
            self.log(f"AI check can say no: {'on' if m.get('on') else 'off'}")
        elif a == "go_on":
            d.go_on()
            self.log("The owner has seen the fall limit and continues")
        elif a == "light":
            b.set("level", max(1, min(10, int(m.get("level", 4)))))
            b.status()
        elif a in ("quiet", "streaming"):
            b.set(a, bool(m.get("on")))
            b.status()
            b.show(force=True)
        elif a == "bot":
            self._change_bot(str(m.get("key")))
        elif a == "reset":
            return self._reset(m)
        elif a == "stock_key":
            keys.save(keys.DATA, str(m.get("key", "")).strip(), str(m.get("secret", "")).strip())
            self.settings.save("stock_key", True)
            self.feeds.again()
            return "Saved in your computer's own key store. Checking it now."
        elif a == "forget_key":
            keys.forget(keys.DATA)
            self.settings.save("stock_key", False)
            self.feeds.again()
        elif a == "rehearse":
            return self._rehearse(m)
        elif a == "account":
            self._account(str(m.get("to")))
        elif a == "exchange_key":
            return self._connect(m)
        elif a == "first_trade":
            return self._try_first(m)
        elif a == "live_start":
            return self._start_live(m)
        elif a == "live_stop":
            if self.live:
                if self.live.held() or not self.idle():
                    raise Refused("Sell what the bot holds with real money first. Pause stops new trades at once")
                home = self.data / "live" / self._place() / self.bot.key
                self._close_live()
                (home / "activation.json").unlink(missing_ok=True)
                self.log("Real money switched off")
        elif a == "live_forget":
            if self.live and self.live.held():
                raise Refused("Sell what the bot holds with real money first")
            self._close_live()
            if x := self._place():
                keys.forget(x)
            self.settings.save("exchange", "")
            self.first = None
        elif a == "settle":
            if self.live:
                self.live.settle(str(m.get("symbol")))
        elif a == "quit":
            self.stop.set()
            return "Wick is closed. You can close this window."
        else:
            raise ValueError("Unknown action")
        return ""

    def _show(self, o: Any) -> None:
        self.bridge.preview(o)
        if self.bridge.offer is None:
            raise Refused(" ".join((self.bridge.pinned or {}).get("lines", ["Not now"])))

    def _drop_offer(self) -> None:
        if self.bridge.offer:
            self.bridge.turn(0)

    def _change_bot(self, key: str) -> None:
        if key not in BOTS:
            raise ValueError("Unknown bot")
        if not self.idle():
            raise Refused("An order is still open. Try again when it is settled.")
        if self.live and self.live.held():
            raise Refused(f"{self.bot.name} holds real money positions and must keep watching them. Sell them first")
        if self.first and not self.first.over:
            raise Refused("The first trade is still running")
        self._end_rehearsal()
        self._close_live()
        old, self.bot = self.practice, BOTS[key]
        self.settings.save("model", key)
        self.bridge.model = key
        self.practice = self._practice()
        self._open_live()
        self.use(self.practice)
        old.close()
        self.feeds.watch(self.bot.symbols, self.bot.size == "4h")
        self.log(f"{self.bot.name} is on duty")

    def _reset(self, m: dict[str, Any]) -> str:
        try:
            budget = D(str(m.get("budget"))).quantize(D(1))
        except InvalidOperation:
            raise ValueError("Enter an amount in dollars") from None
        if not budget.is_finite() or not 10 <= budget <= 100000:
            raise ValueError("Choose between $10 and $100,000 of pretend money")
        if not self.idle():
            raise Refused("An order is still open. Try again when it is settled.")
        folder, old = self.data / "practice" / self.bot.key, self.practice
        self.settings.save("budget", int(budget))
        old.close()
        if folder.exists():
            folder.rename(folder.with_name(f"{self.bot.key}-until-{datetime.now():%Y%m%d-%H%M%S}"))
        self.practice = self._practice()
        if self.bridge.desk is old:
            self.use(self.practice)
        self.log(f"New practice account with ${budget:,}. The old records are kept")
        return "New practice account. The old records are kept in the data folder."

    def _rehearse(self, m: dict[str, Any]) -> str:
        if m.get("stop"):
            if not self.idle():
                raise Refused("An order is still open. Try again when it is settled.")
            self._end_rehearsal()
            return "Rehearsal ended"
        a = live.Activation.make(live.Limits.read(m), m.get("yes"), self.feeds.now())
        self._end_rehearsal()
        self.rehearsal = live.Rehearsal(":memory:", self.bot, self.feeds, a, risk=self.practice.risk, ai_veto=self.practice.ai_veto)
        self.use(self.rehearsal)
        self.log("Rehearsal started on the simulated broker")
        return "Rehearsal started. No real order can leave."

    def _end_rehearsal(self) -> None:
        if self.rehearsal:
            if self.bridge.desk is self.rehearsal:
                self.use(self.practice)
            self.rehearsal.close()
            self.rehearsal = None

    # --- the loop ---
    def _find(self) -> None:
        """Looks for the robot in its own thread, because waiting for a hello takes seconds."""
        said = ""
        while not self.stop.is_set():
            if self.link is None:
                found = [self.port] if self.port else candidates()
                for name in found:
                    r = probe(name)
                    if isinstance(r, str):
                        text = f"{name}: {r}"
                        if text != said:
                            self.robot, said = text, text
                        continue
                    with self.lock:
                        self.link, hello = r
                        said, self.model_seen = "", str(hello.get("model"))
                        self.robot = f"Wick connected, robot program {hello.get('fw')}"
                        self.log(self.robot)
                        if "model" not in self.settings.v and self.model_seen in BOTS and self.model_seen != self.bot.key and self.idle():
                            self._change_bot(self.model_seen)
                        self.bridge.receive(hello)
                    break
                if not found and self.model_seen is None:
                    self.robot = "No robot connected"
            self.stop.wait(1)

    def step(self) -> None:
        with self.lock:
            if self.link is not None:
                for m in self.link.read():
                    self.bridge.receive(m)
                if not self.link.open:
                    self.link = None
                    self.bridge.disconnected()
                    self.robot = "Wick was unplugged. New trades are paused"
            self.bridge.tick()
            self._keep_going()
            for d in self.desks():
                if d is not self.bridge.desk:         # the account in the background still needs its exits
                    for c in d.tick().closed:
                        self.log(f"{d.name}: closed {c.symbol}. {c.reason}")

    def run(self) -> None:
        self.feeds.start()
        threading.Thread(target=self._find, daemon=True, name="robot").start()
        while not self.stop.is_set():
            self.step()
            time.sleep(0.01 if self.link else 0.05)

    def close(self) -> None:
        self.stop.set()
        self.feeds.close()
        with self.lock:
            if self.link:
                self.link.close()
            self.practice.close()
            for d in (self.rehearsal, self.live):
                if d:
                    d.close()


def serve(app: App, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """The page, for this computer only. The address holds a one time secret, so no other program or website can press a button."""
    token = secrets.token_urlsafe(24)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def reply(self, body: bytes, kind: str = "application/json", code: int = 200) -> None:
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def ok(self) -> bool:
            here = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            origin = self.headers.get("Origin")
            good = self.headers.get("Host") in here and (origin is None or origin.removeprefix("http://") in here)
            if not good:
                self.reply(b"{}", code=403)
            return good

        def secret(self) -> bool:
            good = secrets.compare_digest(self.headers.get("X-Wick", "").encode(), token.encode())
            if not good:
                self.reply(json.dumps({"error": "This page is from an earlier start. Close it and open the companion again."}).encode(), code=403)
            return good

        def do_GET(self) -> None:
            if not self.ok():
                return
            path = self.path.split("?")[0]
            if path == "/api/state":
                if self.secret():
                    with app.lock:
                        body = json.dumps(app.state(), default=str).encode()
                    self.reply(body)
                return
            name = "index.html" if path == "/" else path.lstrip("/")
            if re.fullmatch(r"[a-z0-9_-]+\.(html|css|js|svg)", name) and (WEB / name).is_file():
                self.reply((WEB / name).read_bytes(), TYPES[Path(name).suffix])
            else:
                self.reply(b"", code=404)

        def do_POST(self) -> None:
            if not self.ok() or not self.secret():
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
                m = json.loads(self.rfile.read(n)) if 0 < n <= 8192 and self.path == "/api/do" else None
                if not isinstance(m, dict):
                    raise ValueError("Unknown request")
                with app.lock:
                    said = app.do(m)
                self.reply(json.dumps({"ok": True, "text": said}).encode())
            except (Refused, LiveRefused, keys.NoStore, ValueError, TypeError) as e:
                self.reply(json.dumps({"error": str(e)}).encode(), code=400)

    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True, name="page").start()
    return s, f"http://127.0.0.1:{s.server_port}/#{token}"

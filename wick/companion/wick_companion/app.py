"""The companion's window: a page on this computer only, and the loop that connects robot, prices and account."""
from __future__ import annotations

import html
import json
import re
import secrets
import sys
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import asdict
from datetime import datetime
from decimal import InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, keys, live, notify, pace, reports, terms
from .alerts import KINDS, PLUS, Alerts
from .bots import BOTS, NAMES, kind
from .bridge import AUTO_PHRASE, Bridge
from .desk import D, LiveRefused, Refused, money, num
from .exchange import BadKey, NoAnswer, Refusal
from .feeds import OFF, SOURCES, Feeds, waits
from .link import candidates, probe
from .opinion import Opinions
from .platforms import PLATFORMS
from .plus import WARN, Plus
from .practice import PracticeDesk, describe
from .risk import DEFAULT, LEVELS
from .signin import SIGNED_IN, SignIn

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
    def __init__(self, settings: Any, data: Path, *, feeds: Feeds | None = None, port: str | None = None, log: Any = print, make: Any = lambda x, key, secret: PLATFORMS[x](key, secret), threads: bool = True):
        self.settings, self.data, self.port, self.lock = settings, data, port, threading.RLock()
        self.feeds = feeds or Feeds(lambda: keys.load(keys.DATA))
        self.events: list[dict[str, str]] = []
        self.print, self.make, self.threads = log, make, threads
        self.signin, self.page_port, self.browse = SignIn(), 0, webbrowser.open
        self.link: Any = None
        self.robot = "No robot connected"
        self.model_seen: str | None = None
        self.bot = BOTS.get(settings.v.get("model", ""), BOTS["tux"])
        self.seen: dict[str, dict[str, Any]] = {}           # what each platform said when it was connected
        if x := settings.v.get("exchange"):                 # the one exchange of version 1.2
            settings.save("real", {"crypto": x, **settings.v.get("real", {})})
            settings.save("exchange", "")
        self.plus, self.alerts, self.opinions = Plus(settings, self.feeds.now), Alerts(self, data / "alerts.json"), Opinions(self)
        self.checked, self.month, self._made = -1e9, "", (-1e9, "", {})
        self.practice = self._practice()
        self.demo: live.Demo | None = None
        self.rehearsal: live.Rehearsal | None = None
        self.live: live.Live | None = None
        self.first: live.FirstTrade | None = None
        self._open_demo()
        self.bridge = Bridge(self.base(), lambda m: self.link.send(m) if self.link else None, model=settings.v.get("model"), level=settings.v.get("level", 4),
                             quiet=settings.v.get("quiet", False), streaming=settings.v.get("streaming", False), save=settings.save, log=self.log, tell=self.tell)
        self._open_live()
        if self.live and settings.v.get("account") == "live":
            self.bridge.use(self.live)
        self._mode()
        self.bridge.reconcile()
        self.feeds.watch(self.bot.symbols)
        self.stop, self.fresh = threading.Event(), False

    def log(self, text: str) -> None:
        self.print(text)
        self.events = [{"at": datetime.now().astimezone().isoformat(timespec="seconds"), "text": text}, *self.events[:99]]

    def tell(self, desk: PracticeDesk, x: Any) -> None:
        """A filled order or a finished trade."""
        self.alerts.order(desk, x)

    def notify(self, title: str, text: str) -> None:
        """A message outside the window. The phone app has its own way."""
        if self.threads:
            notify.aside(lambda: notify.desktop(title, text))

    def send_phone(self, topic: str, title: str, text: str) -> None:
        if self.threads:
            notify.aside(lambda: notify.phone(topic, title, text))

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
        if not terms.agreed(self.settings):
            if not b.paused:
                b.pause("TERMS")                        # also when the robot's own button resumed it
            return
        if (b.auto or self.fresh) and b.paused and not b.checking and not self.settings.v.get("held", False) and (b.why in ("START", "ACCOUNT CHANGED", "BOT CHANGED", "TERMS") or (b.why == "USB LOST" and (b.linked or self.model_seen is None))):
            b.resume(app=True)
        self.fresh = self.fresh and b.paused        # with Ask me first only the very first start needs no Resume

    @property
    def new(self) -> bool:
        """Has the owner not started a bot yet? Who used an earlier version is not asked again."""
        v = self.settings.v
        return not (any(k in v for k in ("met", "auto", "held", "real", "demo", "exchange")) or any(d.db.execute("SELECT 1 FROM intents").fetchone() for d in self.desks()))

    def _begin(self, m: dict[str, Any]) -> None:
        """The first start: one choice, then the bot works with pretend money."""
        key = str(m.get("key"))
        if key not in BOTS:
            raise ValueError("Unknown bot")
        new = self.new
        if key != self.bot.key:
            self._change_bot(key)
        if new:
            self.settings.save("auto", sorted(BOTS) if m.get("on") is not False else [])        # practice only: real money has its own switch for each bot
            self.settings.save("met", True)
            self.fresh = True
        self._mode()

    def desks(self) -> list[PracticeDesk]:
        return [d for d in (self.practice, self.demo, self.rehearsal, self.live) if d]

    def idle(self) -> bool:
        """No order on its way in any account."""
        return all(not d.db.execute("SELECT 1 FROM intents WHERE state IN ('PENDING','PARTIAL','UNKNOWN')").fetchone() for d in self.desks())

    # --- platforms ---
    def base(self) -> PracticeDesk:
        """The practice account in use: with a connected practice platform, the one whose orders really go there."""
        return self.demo or self.practice

    def _chosen(self, which: str) -> dict[str, str]:
        """The owner's platforms by kind of market. which is "demo" or "real"."""
        return {k: x for k, x in self.settings.v.get(which, {}).items() if x in PLATFORMS and k in PLATFORMS[x].kinds and PLATFORMS[x].practice is (which == "demo")}

    def _exchange(self, x: str) -> Any:
        k = keys.load(x)
        return self.make(x, *k) if k else None

    def _open_demo(self) -> None:
        self.demo, v = None, self.settings.v
        have = [e for k, x in self._chosen("demo").items() if any(kind(s) == k for s in self.bot.symbols) and (e := self._exchange(x))]
        if have:
            self.demo = live.Demo(self.data / "demo" / self.bot.key, self.bot, self.feeds, have, start=self.threads, budget=D(v.get("budget", 1000)), risk=v.get("risk", DEFAULT), ai_veto=v.get("ai_veto", False))

    def _open_live(self) -> None:
        """Real holdings are watched from the first second, also when the activation has ended or practice is on the screen."""
        root = self.data / "live"
        home = root / self.bot.key
        for x in PLATFORMS:                                 # version 1.2 kept the records under the exchange
            old = root / x / self.bot.key
            if old.exists() and not home.exists():
                old.rename(home)
                (home / "exchange.sqlite").rename(home / f"{x}.sqlite")
        ready = [x for k, x in self._chosen("real").items() if live.proven(root, x) and any(kind(s) == k for s in self.bot.symbols)]
        have = [e for x in ready if (e := self._exchange(x))]
        a = live.Live.remembered(home)
        if a and have and len(have) == len(ready):
            self.live = live.Live(home, self.bot, self.feeds, have, a, start=self.threads, risk=self.settings.v.get("risk", DEFAULT), ai_veto=self.settings.v.get("ai_veto", False))

    def _first(self, x: str) -> dict[str, Any] | None:
        f = self.data / "live" / x / "first-trade.json"
        return json.loads(f.read_text()) if f.exists() else None

    def _live_state(self) -> dict[str, Any]:
        f, d = self.first, self.live
        ks = list(dict.fromkeys(kind(s) for s in self.bot.symbols))
        demo, chosen = self._chosen("demo"), self._chosen("real")
        now = {p.exchange.key: p for y in (self.demo, d) if y for p in y.broker.parts}

        def shown(x: str) -> dict[str, Any]:
            e, p = PLATFORMS[x], now.get(x)
            m = p.money if p else None
            free = str(m.free.get(e.QUOTE, D(0)).quantize(D("0.01"))) if m else self.seen.get(x, {}).get("free")
            return {"key": x, "name": e.name, "practice": e.practice, "kinds": e.kinds, "where": e.where, "fees": e.fees, "keys_url": e.keys_url, "fees_url": e.fees_url, "quote": e.QUOTE, "one_key": x.startswith("oanda"), "unit": e.unit,
                    "sign_in": x == keys.DATA and self.signin.on, "on": x in demo.values() or x in chosen.values(), "free": free, "problem": p.problem if p else "", "first": None if e.practice else self._first(x)}
        return {"platforms": [shown(x) for x in PLATFORMS], "kinds": ks, "demo": demo, "chosen": chosen, "ready": any(live.proven(self.data / "live", x) for k, x in chosen.items() if k in ks),
                "trying": {"key": f.exchange.key, "lines": f.lines, "over": f.over, "good": f.good} if f else None,
                "on": bool(d), "symbols": d.bot.symbols if d else [], "limits": {**{k: str(v) for k, v in asdict(d.activation.limits).items()}, "until": d.activation.until.isoformat(), "over": self.feeds.now() >= d.activation.until} if d else None,
                "held": len(d.held()) if d else 0, "problem": d.broker.problem if d else "",
                "missing": [s for y in (self.bridge.desk,) if isinstance(y, live.AtPlatform) for s in y.held() if y.missing(s)],
                "guarded": [s for y in (self.bridge.desk,) if isinstance(y, live.AtPlatform) for s in y.held() if y.guarded(s)]}

    def _free_to_change(self, x: str) -> None:
        """A platform where a bot holds something stays connected, so that nothing is left unwatched."""
        for d in (self.demo, self.live):
            if d and any(p.exchange.key != x and set(p.exchange.kinds) & set(PLATFORMS[x].kinds) and p.exchange.practice is PLATFORMS[x].practice or p.exchange.key == x for p in d.broker.parts):
                held = [s for s in d.held() if d.broker.at(s) and kind(s) in PLATFORMS[x].kinds]
                if held or not self.idle():
                    raise Refused(f"Sell what the bot holds at {d.broker.at(held[0]).exchange.name} first" if held else "An order is still open. Try again when it is settled.")
        if self.first and not self.first.over:
            raise Refused("The first trade is still running")

    def ask_platform(self, m: dict[str, Any]) -> None:
        """Try a new key before it is kept. This waits for the internet, so it runs outside the lock and holds up no stop."""
        x = str(m.get("platform"))
        if x not in PLATFORMS:
            raise ValueError("Choose a platform")
        key, secret = str(m.get("key", "")).strip(), str(m.get("secret", "")).strip()
        if not key and (k := keys.load(x)):                 # a key that is already in the key store
            key, secret = k
        if not key:
            raise ValueError("Enter the key")
        if x == keys.DATA and key != SIGNED_IN and not key.startswith("PK"):
            raise ValueError("Use the key of your Alpaca paper account. It starts with PK.")
        e = self.make(x, key, secret)
        try:
            a = e.account()
        except (BadKey, Refusal) as why:
            hint = " Is it a key of the practice account? Each kind has its own." if x.startswith("oanda") else ""
            raise Refused(f"{why}.{hint}".replace("..", ".")) from None
        except NoAnswer:
            raise Refused(f"No answer from {e.name}. Is the internet working?") from None
        if not a.trades:
            raise Refused(f"{e.name} does not let this key trade. Allow trading for it and connect again")
        m |= {"key": key, "secret": e._secret, "free": str(a.free.get(e.QUOTE, D(0)).quantize(D("0.01")))}

    def _connect(self, m: dict[str, Any]) -> str:
        x = str(m.get("platform"))
        if x not in PLATFORMS or "free" not in m:
            raise ValueError("Choose a platform")
        self._free_to_change(x)
        e = PLATFORMS[x]
        keys.save(x, m["key"], m["secret"])
        self.seen[x] = {"free": m["free"]}
        which = "demo" if e.practice else "real"
        self.settings.save(which, {**self._chosen(which), **{k: x for k in e.kinds}})
        if x == keys.DATA:
            self.settings.save("stock_key", True)
            self.feeds.again()
        self.first = None if not e.practice else self.first
        self._reopen(which)
        self.log(f"{e.name} connected by the owner")
        return f"{e.name} is connected. Free there: {m['free']} {e.QUOTE}."

    def signed_in(self, q: dict[str, str]) -> str:
        """The browser is back from Alpaca. The questions to the internet run outside the lock."""
        m = {"action": "connect", "platform": keys.DATA, "key": SIGNED_IN, "secret": self.signin.finish(q)}
        self.ask_platform(m)
        with self.lock:
            return self.do(m)

    def _disconnect(self, m: dict[str, Any]) -> str:
        x = str(m.get("platform"))
        if x not in PLATFORMS:
            raise ValueError("Choose a platform")
        self._free_to_change(x)
        which = "demo" if PLATFORMS[x].practice else "real"
        self.settings.save(which, {k: y for k, y in self._chosen(which).items() if y != x})
        keys.forget(x)
        self.seen.pop(x, None)
        if x == keys.DATA:
            self.settings.save("stock_key", False)
            self.feeds.again()
        self._reopen(which)
        self.log(f"{PLATFORMS[x].name} disconnected, its key is removed")
        return ""

    def _reopen(self, which: str) -> None:
        """Take over a change of platforms. The account on the screen stays the same kind."""
        if which == "real":
            was = self.live is not None and self.bridge.desk is self.live
            self._close_live()
            self._open_live()
            if was and self.live:
                self._account("live")
            return
        shown = self.bridge.desk in (self.demo, self.practice)
        if self.demo:
            self.demo.close()                               # first, so that two threads never work with the same records
        self._open_demo()
        if shown:
            self.use(self.base())

    # --- real money ---
    def _try_first(self, m: dict[str, Any]) -> str:
        if m.get("yes") is not True:
            raise ValueError("Hold the button to start")
        if self.first and not self.first.over:
            raise Refused("It is already running")
        x = str(m.get("platform"))
        if x not in self._chosen("real").values() or (e := self._exchange(x)) is None:
            raise Refused("Connect your account first")
        self.first = live.FirstTrade(self.data / "live" / e.key, e)
        threading.Thread(target=self.first.run, daemon=True, name="first trade").start()
        self.log(f"First real trade at {e.name} started by the owner")
        return ""

    def _start_live(self, m: dict[str, Any]) -> str:
        a = live.Activation.make(live.Limits.read(m), m.get("yes"), self.feeds.now(), hours=24 * live.DAYS)
        if live.fits(self.bot) is None:
            raise Refused(f"{self.bot.name}'s markets can't be traded with real money yet")
        home = self.data / "live" / self.bot.key
        if not any(live.proven(self.data / "live", x) and any(kind(s) == k for s in self.bot.symbols) for k, x in self._chosen("real").items()):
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
        d = {"practice": self.base(), "rehearsal": self.rehearsal, "live": self.live}.get(to)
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
            "version": __version__, "first": self.new, "account": "rehearsal" if d is reh and reh else "live" if d is self.live and d else "practice", "live": self._live_state(), "account_name": d.name, "account_note": d.note,
            "bot": {**asdict(self.bot)}, "bots": [{"key": x.key, "name": x.name, "line": x.line, "accent": x.accent, "symbols": x.symbols, "rule_text": x.rule_text, "week": x.week, "tested": x.tested, "off": list(dict.fromkeys(kind(y) for y in x.symbols if waits(x, y))), "on": not all(waits(x, y) for y in x.symbols), "auto": self._tag(x.key) in self.settings.v.get("auto", [])} for x in BOTS.values()], "names": NAMES,
            "paused": b.paused, "pause_why": b.why, "checking": b.checking, "auto": b.auto, "streaming": hide, "level": b.level, "quiet": b.quiet,
            "robot": {"text": self.robot, "linked": b.linked, "shell": self.model_seen},
            "risk": d.risk, "levels": {k: {"name": v.name, "text": v.text, "risk": float(v.risk), "position": float(v.position), "daily": float(v.daily), "fall": float(v.fall)} for k, v in LEVELS.items()},
            "ai_veto": d.ai_veto, "halt": d.halt(), "fallen": bool(d.get("fallen")), "sources": SOURCES, "off": sorted(OFF), "stock_key": self.settings.v.get("stock_key", False), "problems": self.feeds.problem,
            "markets": [describe(d, s) for s in d.bot.symbols],
            "terms": {"version": terms.VERSION, "agreed": terms.agreed(self.settings), "at": self.settings.v.get("terms", {}).get("at")},
            "plus": self._plus_state(), "alerts": self._alert_state(hide), "opinions": {} if hide else {x: y for x in d.bot.symbols if (y := self.opinions.of(d, x))},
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
            "events": self.events, "reports": self._report(),
        }
        return out

    def _plus_state(self) -> dict[str, Any]:
        t, on = self.plus.until, self.plus.on
        return {"on": on, "until": t.isoformat() if t else None, "left": self.plus.left, "soon": on and self.plus.left <= WARN, "ai": self.opinions.wanted, "ai_off": self.opinions.why_not}

    def _alert_state(self, hide: bool) -> dict[str, Any]:
        return {"kinds": [{"key": k, "text": t, "plus": k in PLUS, "on": k not in self.settings.v.get("alerts_off", [])} for k, t in KINDS.items()],
                "phone": None if hide else self.settings.v.get("alerts_phone") or None, "list": [{"at": x["at"], "title": x["title"], "text": x["plain" if hide else "text"]} for x in self.alerts.list[:30]]}

    def _report(self) -> dict[str, Any] | None:
        """The month on the page. Counted again every 15 seconds, because the ledgers are read from the disk."""
        if not self.plus.on:
            return None
        at, month, made = self._made
        if pace.now() - at > 15 or month != self.month or not made:
            have = reports.months(self.data)
            show = self.month if self.month in have else have[0] if have else ""
            made = {"months": [{"key": m, "title": reports.title(m)} for m in have], "shown": reports.make(self.data, show) if show else None}
            self._made = (pace.now(), self.month, made)
        return made

    @staticmethod
    def _digest(p: dict) -> str:
        from . import wick_proto
        return wick_proto.digest(p)

    # --- what the page may do ---
    def asked(self, m: Any) -> dict[str, Any]:
        """One action of the page, with an answer that never raises for what the owner can put right."""
        try:
            if not isinstance(m, dict):
                raise ValueError("Unknown request")
            if m.get("action") == "connect":
                self.ask_platform(m)
            with self.lock:
                return {"ok": True, "text": self.do(m)}
        except (Refused, LiveRefused, keys.NoStore, ValueError, TypeError) as e:
            return {"error": str(e)}

    def do(self, m: dict[str, Any]) -> str:
        """One action. Returns a sentence for the owner, or raises Refused or ValueError with one."""
        b, d, a = self.bridge, self.bridge.desk, m.get("action")
        if not terms.agreed(self.settings) and a not in ("agree", "pause", "quit", "streaming", "sell", "cancel") and not (a == "approve" and b.offer and not b.offer[1].opens):
            raise Refused("Read and accept the Terms of Use first")
        locked = b.streaming and a not in ("pause", "streaming", "quit", "agree")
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
        elif a == "begin":
            self._begin(m)
        elif a == "bot":
            self._change_bot(str(m.get("key")))
        elif a == "reset":
            return self._reset(m)
        elif a == "rehearse":
            return self._rehearse(m)
        elif a == "account":
            self._account(str(m.get("to")))
        elif a == "connect":
            return self._connect(m)
        elif a == "sign_in":
            self.browse(self.signin.begin(self.page_port))
            return "Alpaca opens in your browser. Come back here afterwards."
        elif a == "disconnect":
            return self._disconnect(m)
        elif a == "first_trade":
            return self._try_first(m)
        elif a == "live_start":
            return self._start_live(m)
        elif a == "live_stop":
            if self.live:
                if self.live.held() or not self.idle():
                    raise Refused("Sell what the bot holds with real money first. Pause stops new trades at once")
                home = self.data / "live" / self.bot.key
                self._close_live()
                (home / "activation.json").unlink(missing_ok=True)
                self.log("Real money switched off")
        elif a == "settle":
            if isinstance(d, live.AtPlatform):
                d.settle(str(m.get("symbol")))
        elif a == "agree":
            terms.agree(self.settings, m, self.feeds.now())
            self.log(f"Terms of Use {terms.VERSION} accepted by the owner")
        elif a == "plus_code":
            said = self.plus.add(str(m.get("code", ""))[:400])
            self.log(said)
            return said
        elif a == "alert":
            if m.get("kind") not in KINDS:
                raise ValueError("Unknown alert")
            self.settings.save("alerts_off", sorted(set(self.settings.v.get("alerts_off", [])) - {m["kind"]} | (set() if m.get("on") else {m["kind"]})))
        elif a == "alert_phone":
            if m.get("on") and not self.plus.on:
                raise Refused("Alerts to your phone are part of Wick Plus")
            self.settings.save("alerts_phone", notify.topic() if m.get("on") else "")
        elif a == "alert_test":
            self.notify("Wick", "This is how an alert looks.")
            if (t := self.settings.v.get("alerts_phone")) and self.plus.on:
                self.send_phone(t, "Wick", "This is how an alert looks.")
            return "Sent. It should appear in a few seconds."
        elif a == "ai_outside":
            self.settings.save("ai_outside", bool(m.get("on")))
        elif a == "ask_ai":
            if w := self.opinions.why_not:
                raise Refused(w)
            self.opinions.ask(d, str(m.get("symbol")), again=True)
        elif a == "report":
            self.month = str(m.get("month"))
        elif a == "save_report":
            r = (self._report() or {}).get("shown")
            if not r:
                raise Refused("There is no report yet")
            f = self.data / "reports" / f"wick-{r['month']}.csv"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(reports.table(r), encoding="utf-8")
            return f"Saved: {f}"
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
        old, self.bot = [d for d in (self.practice, self.demo) if d], BOTS[key]
        self.settings.save("model", key)
        self.bridge.model = key
        self.practice = self._practice()
        self._open_demo()
        self._open_live()
        self.use(self.base())
        for d in old:
            d.close()
        self.feeds.watch(self.bot.symbols)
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
        old = self.base()
        if old is self.demo and any(kind(s) not in OFF for s in old.held()):
            raise Refused("Sell what the bot holds in your practice account first")
        folder = self.data / ("demo" if old is self.demo else "practice") / self.bot.key
        self.settings.save("budget", int(budget))
        old.close()
        if folder.exists():
            folder.rename(folder.with_name(f"{self.bot.key}-until-{datetime.now():%Y%m%d-%H%M%S}"))
        if old is self.demo:
            self._open_demo()
        else:
            self.practice = self._practice()
        if self.bridge.desk is old:
            self.use(self.base())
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
                self.use(self.base())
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
                        self.tell(d, c)
            if pace.now() - self.checked >= 2:
                self.checked = pace.now()
                self.alerts.check()
                self.opinions.check()

    def run(self) -> None:
        self.feeds.start()
        threading.Thread(target=self._find, daemon=True, name="robot").start()
        while not self.stop.is_set():
            pace.wait(self.stop)
            self.step()
            time.sleep(0.01 if self.link else 0.05)

    def close(self) -> None:
        self.stop.set()
        self.feeds.close()
        with self.lock:
            if self.link:
                self.link.close()
            self.practice.close()
            for d in (self.demo, self.rehearsal, self.live):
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
                self.reply(json.dumps({"error": "This page is from an earlier start. Close it and open Wick again."}).encode(), code=403)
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
            if path == "/alpaca":                       # needs no secret of the page: only the sign-in that this app began is accepted
                try:
                    said = app.signed_in(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query)))
                except (Refused, LiveRefused, keys.NoStore, ValueError) as e:
                    said = str(e)
                self.reply(f"<!doctype html><meta charset=utf-8><title>Wick</title><h1>Wick</h1><p>{html.escape(said)}</p><p>You can close this tab and go back to Wick.</p>".encode(), TYPES[".html"])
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
            except ValueError:
                m = None
            said = app.asked(m)
            self.reply(json.dumps(said).encode(), code=400 if "error" in said else 200)

    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    s.daemon_threads = True
    app.page_port = s.server_port
    threading.Thread(target=s.serve_forever, daemon=True, name="page").start()
    return s, f"http://127.0.0.1:{s.server_port}/#{token}"

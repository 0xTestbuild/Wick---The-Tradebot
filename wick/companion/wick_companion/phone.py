"""Wick inside a phone: the same bots, limits and platforms, in one process with the phone app around it. See wick/phone.

The shell (Java on Android, Swift on an iPhone) shows the page and calls `call`. There is no web server and no open port. For what
only the phone can do, Python calls the shell's `host`: the key store, notifications, opening a page of a platform.

A phone puts apps to sleep. So trading in the background works in short looks: the shell wakes Wick, `look` runs prices, rules,
stops and orders once through, and Wick rests again. Stops at a connected platform also work in between, and with the phone off.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from . import keys, pace
from .app import WEB, App
from .bots import BOTS, NAMES, kind
from .bridge import closed_card
from .desk import FILLED, Closed, usd
from .feeds import NY, Feeds
from .live import AtPlatform
from .rules import Bars

OLD_DAYS = 30                   # older bars of four hours are fetched again from the start
KEEP = 1500                     # bars of four hours that are kept


class HostStore:
    """The phone's key store: Android Keystore or the iPhone's Keychain. Same three methods as keyring."""

    def __init__(self, host: Callable[[str, str], str]):
        self.host = host

    def _ask(self, what: str, name: str, value: str | None = None) -> dict[str, Any]:
        m = json.loads(self.host("key_" + what, json.dumps({"name": name, "value": value})) or "{}")
        if m.get("error"):
            raise keys.NoStore("The phone's key store does not answer. Unlock the phone and try again.")
        return m

    def get_password(self, service: str, name: str) -> str | None:
        return self._ask("get", name).get("value")

    def set_password(self, service: str, name: str, value: str) -> None:
        self._ask("set", name, value)

    def delete_password(self, service: str, name: str) -> None:
        self._ask("forget", name)


class SavedFeeds(Feeds):
    """Keeps the downloaded history on the phone, so a short look in the background needs only what is new. Prices are never kept."""

    def __init__(self, folder: Path, *a: Any, **kw: Any):
        super().__init__(*a, **kw)
        self.folder, self.done, self.ecb_at = folder, {}, -1e9
        folder.mkdir(parents=True, exist_ok=True)
        for name, where in (("days", self.bars), ("four", self.four)):
            try:
                m = json.loads((folder / f"{name}.json").read_text())
                for s, x in m["bars"].items():
                    b = Bars(x["day"], *(np.array(x[f], float) for f in "hlc"))
                    if len(b.day) and len(b.day) == len(b.h) == len(b.l) == len(b.c) and (name == "days" or b.day[-1][:10] > f"{self.now() - timedelta(days=OLD_DAYS):%Y-%m-%d}"):
                        where[s] = b
                if name == "days":
                    self.done = {s: d for s, d in m["done"].items() if s in where}
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def _day(self, k: str) -> str:
        return f"{self.now().astimezone(NY if k == 'stock' else timezone.utc):%Y-%m-%d}"

    def _save(self, name: str, where: dict[str, Bars]) -> None:
        n = KEEP if name == "four" else 0
        out = {s: {"day": b.day[-n:], **{f: getattr(b, f)[-n:].tolist() for f in "hlc"}} for s, b in where.items() if kind(s) != "fx"}
        t = self.folder / f"{name}.new"
        t.write_text(json.dumps({"bars": out, "done": self.done}))
        t.replace(self.folder / f"{name}.json")

    def _alpaca(self, k: str, what: str, syms: list[str]) -> None:
        if what == "bars" and all(self.done.get(s) == self._day(k) for s in syms):
            return                                      # yesterday is the newest finished day, and it is here
        before = {s: self.four.get(s) for s in syms}
        super()._alpaca(k, what, syms)
        if what == "bars":
            yesterday = f"{datetime.fromisoformat(self._day(k)) - timedelta(days=1):%Y-%m-%d}"
            for s in syms:
                if s in self.bars and (k == "stock" or self.bars[s].day[-1] >= yesterday):
                    self.done[s] = self._day(k)
            self._save("days", self.bars)
        elif what == "four" and any(self.four.get(s) is not before[s] for s in syms):
            self._save("four", self.four)

    def _ecb(self) -> None:
        if pace.now() - self.ecb_at < 3 * 3600 and "EUR/USD" in self.quotes:
            return                                      # published once a day
        super()._ecb()
        self.ecb_at = pace.now()


class PhoneApp(App):
    def __init__(self, *a: Any, host: Callable[[str, str], str], system: str, **kw: Any):
        self.host, self.system, self.looked, self.broken = host, system, "", ""
        super().__init__(*a, **kw)

    def tell(self, desk: Any, x: Any) -> None:
        """Every finished order becomes a notification. The amounts stay hidden in streaming mode."""
        if isinstance(x, Closed):
            title = f"{self.bot.name} sold {NAMES.get(x.symbol, x.symbol)}"
            big = closed_card(x)["big"]
            text = "Open Wick to see the result." if self.bridge.streaming else f"{big[0]}{big[1:].lower()} after fees. {x.reason}."
        elif x.state == FILLED and x.side == "BUY":
            title = f"{self.bot.name} bought {NAMES.get(x.symbol, x.symbol)}"
            text = "Open Wick to see the trade." if self.bridge.streaming else f"{usd(x.filled * x.price)} at {x.price:f}."
        else:
            return
        self.host("notify", json.dumps({"title": title, "text": ("Real money. " if desk.mode == "LIVE" else "Practice. ") + text}))

    def state(self) -> dict[str, Any]:
        v = self.settings.v
        return {**super().state(), "phone": {"system": self.system, "first": not v.get("met", False), "stay_on": v.get("stay_on", False), "looked": self.looked}}

    def do(self, m: dict[str, Any]) -> str:
        a = m.get("action")
        if a == "begin":                                # the first start: one choice, then the bot trades with pretend money
            key = str(m.get("key"))
            if key not in BOTS:
                raise ValueError("Unknown bot")
            if key != self.bot.key:
                self._change_bot(key)
            if not self.settings.v.get("met"):
                self.settings.save("auto", sorted(BOTS))        # practice only: real money has its own switch for each bot
                self.settings.save("met", True)
            self._mode()
            self.host("begin", "{}")
            return ""
        if a == "stay_on":
            self.settings.save("stay_on", bool(m.get("on")))
            self.host("stay_on", json.dumps({"on": bool(m.get("on"))}))
            return ""
        return super().do(m)

    def step(self) -> None:
        """Nobody sees a crash on a phone. So an error is told to the owner once, and Wick tries again instead of going silent."""
        try:
            super().step()
            self.broken = ""
        except Exception as e:
            if self.broken != repr(e):
                self.broken = repr(e)
                self.log(f"Error, trying again: {e!r}")
                self.host("notify", json.dumps({"title": "Wick has a problem", "text": "It keeps trying. Open Wick and look at the log under Trades."}))
            self.stop.wait(5)

    # --- background ---
    def brokers(self) -> list[Any]:
        return [p for d in self.desks() for p in getattr(d.broker, "parts", [])]

    def bare(self) -> bool:
        """Is something held at a platform whose stop does not rest there yet?"""
        return any(d.broker.at(s) and not d.guarded(s) and not d.missing(s) for d in self.desks() if isinstance(d, AtPlatform) for s in d.held())

    def look(self, seconds: float) -> None:
        """Wake up, let every part go round twice, wait for orders on their way and for the stops. Then the caller lets it rest."""
        parts = {id(p): (p, p.rounds) for p in [self.feeds, *self.brokers()]}
        self.wake()
        end = time.monotonic() + seconds
        least = time.monotonic() + min(4, seconds)
        while time.monotonic() < end:
            time.sleep(0.2)
            with self.lock:
                if time.monotonic() > least and not self.bridge.checking and all(p.rounds >= n + 2 for p, n in parts.values()) and self.idle() and not self.bare():
                    break
        self.looked = datetime.now().astimezone().isoformat(timespec="seconds")

    def wake(self) -> None:
        pace.AWAKE.set()

    def rest(self) -> None:
        pace.AWAKE.clear()

    def summary(self) -> dict[str, Any]:
        """What the notification of the running service says, and whether anything needs looks in the background."""
        with self.lock:
            b, d = self.bridge, self.bridge.desk
            eq, held = d.equity(), sum(len(x.held()) for x in self.desks())
            real = "Real money" if d.mode == "LIVE" else "Practice"
            title = f"{self.bot.name} is trading for you" if b.auto and not b.paused else f"{self.bot.name} is paused" if b.paused else f"{self.bot.name} watches the market"
            text = "Open Wick" if b.streaming else f"{real} account" + (f" {usd(eq)}" if eq is not None else "") + f", {held} open trade{'' if held == 1 else 's'}"
            return {"title": title, "text": text, "paused": b.paused, "needed": self.settings.v.get("met", False) and (held > 0 or not self.idle() or not self.settings.v.get("held", False))}


APP: PhoneApp | None = None
_front, _turn, _gate = threading.Event(), threading.Lock(), threading.Lock()


def start(folder: str, system: str, host: Callable[[str, str], str]) -> None:
    """Called once by the shell. Later calls do nothing, so the service and the page can both ask for it."""
    global APP
    host = getattr(host, "ask", host)                     # on Android this is an object, on an iPhone a function
    with _turn:
        if APP is not None:
            return
        os.environ["WICK_HOME"] = folder
        from .settings import Settings
        keys.STORE = HostStore(host)
        data = Path(folder) / "data"
        data.mkdir(parents=True, exist_ok=True)
        x = PhoneApp(Settings(), data, feeds=SavedFeeds(data / "prices", lambda: keys.load(keys.DATA)), host=host, system=system, log=lambda s: print("Wick:", s, flush=True))
        threading.Thread(target=x.run, daemon=True, name="wick").start()
        APP = x
        if x.settings.v.get("stay_on"):
            host("stay_on", '{"on": true}')


def _look(x: PhoneApp, seconds: str) -> dict[str, Any]:
    with _turn:
        x.look(float(seconds or 20))
        with _gate:
            if not _front.is_set():
                x.rest()
    return x.summary()


def call(what: str, arg: str = "") -> bytes:
    """Everything the shell can ask for. Answers with JSON, or with the bytes of a page's file."""
    if what == "page":
        f = WEB / Path(arg or "index.html").name
        return f.read_bytes() if f.is_file() else b""
    x = APP
    if x is None:
        return b'{"error": "Wick is starting"}'
    out: Any = {}
    if what == "state":
        with x.lock:
            out = x.state()
    elif what == "do":
        try:
            m = json.loads(arg)
        except ValueError:
            m = None
        out = x.asked(m)
    elif what == "front":
        with _gate:
            _front.set()
            x.wake()
    elif what == "back":                                # the page is gone. Finish what runs, then rest
        _front.clear()
        out = _look(x, arg)
    elif what == "look":
        out = _look(x, arg)
    elif what == "summary":
        out = x.summary()
    return json.dumps(out, default=str).encode()

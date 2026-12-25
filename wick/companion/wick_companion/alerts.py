"""What Wick tells its owner without being asked.

Free for everybody: finished orders, a loss limit that stopped new trades, trouble at a platform. A warning about the owner's own money is
never sold. With Wick Plus also: an idea that waits for a yes, a price close to a stop, a large move of something held, a new report.
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from . import notify, reports, rules
from .bots import NAMES
from .desk import CENT, FILLED, Closed, usd
from .desk import money as price

FREE = {"trade": "Every finished order", "limit": "A loss limit stops new trades", "trouble": "Trouble at a connected platform"}
PLUS = {"idea": "A new idea that waits for your yes", "stop": "A price comes close to a stop", "move": "A large move of something you hold", "report": "A new monthly report"}
KINDS = {**FREE, **PLUS}
NEAR = 0.25                 # of the way from the purchase to the stop that is left
LARGE = 2.0                 # times an average day's move
PATIENCE = timedelta(minutes=5)


class Alerts:
    def __init__(self, app: Any, file: Path):
        self.app, self.file = app, file
        self.problems: dict[str, Any] = {}
        try:
            m = json.loads(file.read_text())
            self.sent, self.list = dict(m["sent"]), list(m["list"])
        except (OSError, ValueError, KeyError, TypeError):
            self.sent, self.list = {}, []

    def on(self, kind: str) -> bool:
        return kind not in self.app.settings.v.get("alerts_off", []) and (kind in FREE or self.app.plus.on)

    def say(self, kind: str, title: str, text: str, key: str = "", money: str = "") -> None:
        """One alert, once for each key. money is a sentence with amounts or a platform's own words: never on stream, and never to the outside."""
        if not self.on(kind) or (key and key in self.sent):
            return
        now = self.app.feeds.now()
        if key:
            self.sent[key] = now.isoformat(timespec="seconds")
            self.sent = dict(list(self.sent.items())[-500:])
        full = " ".join(x for x in (text, "" if self.app.bridge.streaming else money) if x)
        self.list = [{"at": now.isoformat(timespec="seconds"), "kind": kind, "title": title, "text": " ".join(x for x in (text, money) if x), "plain": text}, *self.list[:99]]
        self.file.parent.mkdir(parents=True, exist_ok=True)
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps({"sent": self.sent, "list": self.list}))
        new.replace(self.file)
        self.app.notify(title, full or "Open Wick to see more.")
        if (t := self.app.settings.v.get("alerts_phone")) and self.app.plus.on:
            self.app.send_phone(t, title, text or "Open Wick to see more.")

    def order(self, desk: Any, x: Any) -> None:
        kind = "Real money." if desk.mode == "LIVE" else "Practice."
        if isinstance(x, Closed):
            n = x.net.quantize(CENT)
            what = "You broke even" if not n else ("You gained " if n > 0 else "You lost ") + usd(abs(n))
            self.say("trade", f"{desk.bot.name} sold {NAMES.get(x.symbol, x.symbol)}", f"{kind} {x.reason}.", money=f"{what} after fees.")
        elif x.state == FILLED and x.side == "BUY":
            self.say("trade", f"{desk.bot.name} bought {NAMES.get(x.symbol, x.symbol)}", kind, money=f"{usd(x.filled * x.price)} at {price(x.price)}.")

    def check(self) -> None:
        a = self.app
        b, now = a.bridge, a.feeds.now()
        for d in [x for x in (a.base(), a.live) if x]:
            real = "real money" if d.mode == "LIVE" else "practice"
            if w := d.halt():
                self.say("limit", f"{d.bot.name}: new trades stopped", f"{w}, {real}. Open trades keep their stops." + (" New trades wait until you continue." if d.get("fallen") else " New trades go on after 24 hours."),
                         f"limit|{d.bot.key}|{d.mode}|{d.get('fallen') or d.get('halted_until')}")
            w = getattr(d.broker, "problem", "")
            if not w:
                self.problems.pop(d.name, None)
            elif now - self.problems.setdefault(d.name, now) >= PATIENCE:
                # The platform's own words can hold an amount or the owner's internet address, so they stay on this device
                self.say("trouble", f"Trouble at {d.name}", "The connection does not work.", f"trouble|{d.name}|{now:%Y-%m-%d}|{w}", money=w.rstrip(".") + ".")
            if a.plus.on:
                self._held(d, real)
        d = b.desk
        if a.plus.on:
            if not b.auto and not b.paused and d is not a.rehearsal:
                for p in d.plans():
                    if p.ready:
                        s = p.symbol
                        self.say("idea", f"{d.bot.name} has an idea: {NAMES[s]}", f"{p.lines[0]}. Open Wick to see the exact order.", f"idea|{d.bot.key}|{d.mode}|{s}|{d.ruled(s).day[-1]}")
            if last := reports.newest_whole(a.data, now):
                self.say("report", f"Your report for {reports.title(last)} is ready", "Open Wick, Reports.", f"report|{last}")

    def _held(self, d: Any, real: str) -> None:
        for s in d.held():
            p, stop, (i, r), bars = d.side_price(s, "SELL"), float(d.stop_price(s)), d.entry(s), d.feeds.bars.get(s)
            if p is None or d.feeds.why_not(s):
                continue
            p = float(p)
            if stop < p <= stop + NEAR * float(r["stop"]):
                self.say("stop", f"{NAMES[s]} is close to its stop", f"{d.bot.name}, {real}. It is sold by itself if the stop is reached.", f"stop|{i}")
            if bars is not None and len(bars.c) > 30:
                last, day = float(bars.c[-1]), float(rules.wilder(rules.true_range(bars), 14)[-1])
                if day and abs(p - last) >= LARGE * day:
                    self.say("move", f"{NAMES[s]} {'rose' if p > last else 'fell'} {abs(p / last - 1):.1%}", f"That is a large move for one day. {d.bot.name} holds it, {real}.", f"move|{d.mode}|{s}|{bars.day[-1]}")

"""The AI second opinion: a few sentences about one idea, written by Wick's own AI, which is called OG. OG is built and run elsewhere; the
shape of question and answer is here, and wick/ai has a server that speaks it.

The app sends the Wick Plus codes and a handful of rounded figures about a market. No key, no account, no amount, no order, and none of the
owner's words. The answer is only shown. It can't start, stop, change or delay a trade, and without it the bot trades by its rules as always.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import numpy as np

from . import notify, rules
from .bots import BOTS, NAMES
from .desk import Refused
from .exchange import NoAnswer, http

ADDRESS = ""                    # where Wick's AI answers for everybody. Empty until it is open to customers
WAIT, AGAIN = 90, timedelta(minutes=10)
WAKING = (timedelta(minutes=1), timedelta(minutes=3), AGAIN)      # OG sleeps when nobody asks, and the first question wakes it up
VIEWS = {"agree": "Speaks for it", "unclear": "Unclear", "doubt": "Has doubts"}
SIZES = {"1h": "hour", "4h": "four hours", "1d": "day"}
BACK = (1, 5, 21, 63, 250)
FIGURES = {**{f"change_{n}": f"Change over the last {n} bars" if n > 1 else "Change of the last bar" for n in BACK}, "from_50": "Distance from the average of 50 bars", "from_200": "Distance from the average of 200 bars",
           "from_high": "Distance from the highest price of the last 55 bars", "from_low": "Distance from the lowest price of the last 55 bars", "average_move": "Average move of one bar"}


def percent(x: float) -> float:
    return round(100 * float(x), 1) + 0.0


def facts(d: Any, symbol: str) -> dict[str, Any] | None:
    """What the AI gets to see. Only finished bars, so every owner of this bot asks the same question, and one answer can serve them all."""
    b, x = d.ruled(symbol), d.study(symbol)
    if b is None or x is None or len(b.c) < rules.NEED:
        return None
    c = b.c
    now = float(c[-1])
    f = {f"change_{n}": percent(now / float(c[-1 - n]) - 1) for n in BACK if len(c) > n}
    f |= {"from_50": percent(now / float(c[-50:].mean()) - 1), "from_200": percent(now / float(c[-200:].mean()) - 1),
          "from_high": percent(now / float(b.h[-55:].max()) - 1), "from_low": percent(now / float(b.l[-55:].min()) - 1),
          "average_move": percent(float(np.abs(np.diff(c[-22:]) / c[-22:-1]).mean()))}
    return {"bot": d.bot.key, "symbol": symbol, "bar": b.day[-1], "buys": bool(x[0].buy), "rule": x[0].rule, "figures": f}


def checked(m: Any) -> dict[str, Any]:
    """Only a question of this exact shape is a question. So nothing else can be sent, and nobody can use the AI for something else."""
    if not isinstance(m, dict) or set(m) != {"bot", "symbol", "bar", "buys", "rule", "figures"} or m["bot"] not in BOTS:
        raise ValueError("Unknown question")
    b, f = BOTS[m["bot"]], m["figures"]
    if m["symbol"] not in b.symbols or not isinstance(m["bar"], str) or not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d:\d\d)?", m["bar"]) or type(m["buys"]) is not bool:
        raise ValueError("Unknown question")
    if m["rule"] not in b.at(m["symbol"]).rules and not (m["rule"] == "" and not m["buys"]):
        raise ValueError("Unknown question")
    if not isinstance(f, dict) or not f or not set(f) <= set(FIGURES) or not all(type(v) in (int, float) and abs(v) < 100_000 for v in f.values()):
        raise ValueError("Unknown question")
    return {"bot": m["bot"], "symbol": m["symbol"], "bar": m["bar"], "buys": m["buys"], "rule": m["rule"], "figures": {k: round(float(f[k]), 1) + 0.0 for k in FIGURES if k in f}}


def words(m: dict[str, Any]) -> str:
    """The question in plain words, made from Wick's own texts and the figures alone. What can be counted is counted here, not by the AI."""
    b, f = BOTS[m["bot"]].at(m["symbol"]), m["figures"]
    rule = f"What the rules say now: {'buy' if m['buys'] else 'do not buy'}" + (f", from {'its own rule' if m['rule'] == b.rule else 'the added open source rule'}." if m["buys"] else ".")
    out = [f"Market: {NAMES[m['symbol']]}", f"One bar is {'one ' if b.size != '4h' else ''}{SIZES[b.size]}.", f"The bot's rules: {b.rule_text}", rule, "Figures from finished bars:",
           *(f"- {FIGURES[k]}: {v:.1f}%" if k == "average_move" else f"- {FIGURES[k]}: {v:+.1f}%" for k, v in f.items())]
    if f.get("average_move") and "change_1" in f:
        n = abs(f["change_1"]) / f["average_move"]
        out.append(f"- The last bar was {'normal' if n < 2.5 else 'large' if n < 5 else 'huge'}: {n:.1f} times the average move")
    if {"from_50", "from_200"} <= set(f):
        up = (f["from_50"] > 0) + (f["from_200"] > 0)
        out.append(("- The price is below both averages", "- The price is above one average and below the other", "- The price is above both averages")[up])
    if {"change_63", "change_250"} <= set(f):
        up = (f["change_63"] > 0) + (f["change_250"] > 0)
        out.append(("- Both longer changes are falls", "- The two longer changes point in different directions", "- Both longer changes are rises")[up])
    return "\n".join(out)


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


_ONES = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_LARGE = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_LOOSE = {"half": 0.5, "twice": 2, "double": 2, "doubled": 2, "triple": 3, "tripled": 3, "dozen": 12, "dozens": 12, "hundreds": 100, "thousands": 1000, "millions": 10**6, "billions": 10**9}
_WORD = re.compile(r"[a-z]+|\d+(?:\.\d+)?|[%.,;:!?]")
_UNIT = re.compile(r"(percent|%|times|fold|points?|bars?|hours?|days?|nights?|weeks?|months?|quarters?|years?|decades?|dollars?|cents?|euros?|out)$")


def _unit(after: list[str]) -> bool:
    """Is one of the next two words a unit, with no punctuation before it?"""
    return any(_UNIT.match(x) for x in after[:1]) or len(after) == 2 and after[0].isalpha() and bool(_UNIT.match(after[1]))


def spelled(text: str) -> list[float]:
    """The numbers that are written as words. "One of them" or "the two averages" only count things, so one to three matter only before a unit."""
    w, out, i = _WORD.findall(text.lower().replace("-", " ")), [], 0
    while i < len(w):
        if w[i] in _LOOSE:
            out.append(float(_LOOSE[w[i]]))
        if w[i] not in _ONES and w[i] not in _TENS and w[i] not in _LARGE:
            i += 1
            continue
        whole, part, last = 0, 0, ""
        while i < len(w):
            x = w[i]
            if x == "and" and last in _LARGE and i + 1 < len(w) and (w[i + 1] in _ONES or w[i + 1] in _TENS):
                pass
            elif x in _LARGE:
                part = max(part, 1) * _LARGE[x]
                if x != "hundred":
                    whole, part = whole + part, 0
                last = x
            elif x in _TENS and last in ("", *_LARGE) or x in _ONES and (last in ("", *_LARGE) or last in _TENS and _ONES[x] in range(1, 10)):
                part, last = part + _TENS.get(x, _ONES.get(x, 0)), x
            else:
                break
            i += 1
        n = whole + part
        if n not in (1, 2, 3) or _unit(w[i:i + 2]):
            out.append(float(n))
    return out


def numbers_fit(text: str, given: str) -> bool:
    """Every number of an answer, in digits or in words, must be one of the numbers in the question. Digits may be rounded. An invented
    figure makes the answer useless."""
    have = [float(x) for x in _NUMBER.findall(given)] + spelled(given)
    return all(any(round(h, len(n.partition(".")[2])) == float(n) for h in have) for n in _NUMBER.findall(text.replace(",", ""))) and all(n in have for n in spelled(text))


_NEVER = re.compile(r"https?:|www\.|[<>{}\[\]]|\b(guarantee\w*|certain(ly)? to|will (definitely|surely)|risk.free|can'?t lose|you should (buy|sell|invest))\b", re.I)


def answer(m: Any, given: str) -> dict[str, str]:
    """A useful answer, or ValueError. The server and the app both check."""
    if not isinstance(m, dict) or m.get("view") not in VIEWS:
        raise ValueError("no clear view")
    out = {"view": m["view"]}
    for k, most in (("reason", 420), ("watch", 260)):
        t = " ".join(str(m.get(k, "")).split())
        if not 8 <= len(t) <= most or _NEVER.search(t) or not numbers_fit(t, given):
            raise ValueError(f"{k} is not usable")
        out[k] = t
    return out


def reach(method: str, url: str, headers: dict[str, str], body: bytes, wait: float) -> tuple[int, bytes]:
    """Over the internet only encrypted. An AI on this same computer needs no encryption, and no proxy may see the question."""
    if not url.startswith("http://127.0.0.1:"):
        return http(method, url, headers, body, wait)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(url, body, headers, method=method), timeout=wait) as a:
            return a.status, a.read(100_000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(100_000)
    except OSError as e:
        raise NoAnswer(type(e).__name__) from None


class NoReply(Refused):
    """OG gave no reply. It may be waking up, so asking again soon makes sense."""


def ask(address: str, codes: list[str], question: dict[str, Any], send: Callable[..., tuple[int, bytes]] = reach) -> dict[str, Any]:
    """One question to Wick's AI. Raises Refused with a sentence for the owner."""
    try:
        code, body = send("POST", address.rstrip("/") + "/opinion", {"Content-Type": "application/json", "Authorization": "Wick-Plus " + " ".join(codes)}, json.dumps(question).encode(), WAIT)
        m = json.loads(body)
    except (NoAnswer, ValueError):
        raise NoReply("OG can't be reached right now") from None
    if code >= 500 or code == 408:
        raise NoReply("OG is busy" if code == 503 else "OG can't answer right now")
    if code != 200:
        raise Refused({401: "OG did not accept your Wick Plus code", 402: "Your Wick Plus has ended", 429: "That was the last question for today"}.get(code, "OG can't answer right now"))
    try:
        return {**answer(m, words(question)), "model": str(m.get("model", ""))[:60]}
    except ValueError:
        raise Refused("OG gave no useful answer") from None


class Opinions:
    """What was asked and answered on this device. Asking happens in its own thread, outside the lock."""

    def __init__(self, app: Any):
        self.app, self.send = app, reach
        self.known: dict[str, dict[str, Any]] = {}

    @property
    def address(self) -> str:
        """The owner of the AI's computer can point the app at that same computer."""
        a = self.app.settings.v.get("ai_address") or ADDRESS
        return a if a.startswith("https://") or re.match(r"http://127\.0\.0\.1:\d+/?$", a) else ""

    @property
    def wanted(self) -> bool:
        return self.app.settings.v.get("ai_outside", True)

    @property
    def why_not(self) -> str:
        if not self.app.plus.on:
            return "Part of Wick Plus"
        if not self.wanted:
            return "Switched off"
        return "" if self.address else "OG, Wick's own AI, opens soon. Its opinions then appear here by themselves"

    def ask(self, d: Any, symbol: str, again: bool = False) -> None:
        q = None if self.why_not else facts(d, symbol)
        if q is None:
            return
        key, now, old = json.dumps(q), self.app.feeds.now(), self.known.get(symbol)
        if old and old["key"] == key and (old["state"] in ("asking", "ready") or not again and now < old["next"]):
            return
        tries = old["tries"] if old and old["key"] == key and not again else 0
        self.known[symbol] = {"key": key, "state": "asking", "next": now + AGAIN, "tries": tries, "at": now.isoformat(timespec="seconds")}
        address, codes = self.address, [c["code"] for c in self.app.plus.codes]

        def work() -> None:
            try:
                got: dict[str, Any] = {"state": "ready", **ask(address, codes, q, self.send)}
            except NoReply as e:
                got = {"state": "failed", "text": str(e)}
                if tries < len(WAKING):
                    got = {"state": "waking", "tries": tries + 1, "next": self.app.feeds.now() + WAKING[tries]}
            except Refused as e:
                got = {"state": "failed", "text": str(e)}
            except Exception as e:                      # an answer that never comes must not look like one that is on its way
                got = {"state": "failed", "text": f"OG can't answer right now ({type(e).__name__})"}
            with self.app.lock:
                if self.known.get(symbol, {}).get("key") == key:
                    self.known[symbol] |= got
        notify.aside(work)

    def check(self) -> None:
        """Every idea gets its opinion by itself."""
        d = self.app.bridge.desk
        if not self.why_not:
            for p in d.plans():
                if p.ready:
                    self.ask(d, p.symbol)
            for symbol, x in list(self.known.items()):          # also what the owner asked about by hand
                if x["state"] == "waking" and symbol in d.bot.symbols:
                    self.ask(d, symbol)

    def of(self, d: Any, symbol: str) -> dict[str, Any] | None:
        """For the page. An answer about an older bar is not shown."""
        x = self.known.get(symbol)
        if x is None or self.why_not or (q := facts(d, symbol)) is None or json.dumps(q) != x["key"]:
            return None
        return {k: v for k, v in x.items() if k not in ("key", "next", "tries")} | ({"says": VIEWS[x["view"]]} if "view" in x else {})


"""The practice run: six robots, real prices, $1,000 of pretend money each. No order goes anywhere.

python -m wick_companion.six --dir FOLDER            works through every hour completed since the last call, then writes FOLDER/six.json
python -m wick_companion.six --dir FOLDER --coins trend    coins follow the rules of trend.py instead of each robot's own. Without it, or with own, they
                                                     go back. An open trade always ends by the rule that began it
python -m wick_companion.six --dir FOLDER --go-on drake    lets a robot trade again after its fall limit stopped it

It may run at any rhythm. An hour that was missed is worked through later with that hour's own prices, in the same order, so the result does
not depend on when it runs. No trade is ever dated before the start. Prices: Alpaca (crypto), OANDA practice (currencies and US indices, read
only, not to be passed on), Kraken (shares, as tokens that follow the share).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from . import active, popular, trend
from .active import HOUR, Candles
from .feeds import fetch

COINS = ("BTC", "ETH", "SOL", "LTC", "LINK", "DOGE", "AVAX", "BCH", "UNI", "AAVE")
PAIRS = ("EUR/USD", "GBP/USD", "AUD/USD", "NZD/USD", "USD/JPY", "USD/CHF", "USD/CAD")
INDICES = {"S&P 500": "SPX500_USD", "Nasdaq 100": "NAS100_USD", "Dow 30": "US30_USD", "Russell 2000": "US2000_USD"}
SHARES = ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "ORCL", "JPM", "GS", "V", "XOM", "CVX", "JNJ", "LLY", "UNH", "PG", "KO", "MCD", "HON")       # twenty large US companies from different industries
CRYPTO = tuple(f"{c}/USD" for c in COINS)
KIND = {**dict.fromkeys(CRYPTO, "crypto"), **dict.fromkeys(PAIRS, "fx"), **dict.fromkeys(INDICES, "index"), **dict.fromkeys(SHARES, "stock")}
SIDE = {"crypto": 0.0027, "fx": 0.00002, "index": 0.00002, "stock": 0.0002}           # cost of one purchase or sale beside the gap of bid and ask, as tested
ALPACA = "https://data.alpaca.markets/"      # for the owner's private run only. The apps for others leave this file out
SOURCE = {"crypto": "Alpaca", "fx": "OANDA practice prices", "index": "OANDA practice prices", "stock": "Kraken, tokens that follow the share"}
START, RISK, PART = 1000.0, 0.01, 0.25          # level Balanced: 1% of the account lost at a stop, at most a quarter in one trade
DAILY, FALL = 0.03, 0.10                        # the loss limits of level Balanced
COINLIKE = ("crypto", "coin")                    # kinds of markets that the trend rules may trade
NIGHT: dict[str, float] = {}                    # what a year of holding costs, as a part of the money used, where it is charged. Trend trades only
YEAR = 365.25 * 86400
LATE = 300                                      # seconds after the hour until its prices count as complete


@dataclass(frozen=True)
class Robot:
    name: str
    market: str
    symbols: tuple[str, ...]
    rule: str
    size: str
    up: bool
    text: str
    week: float                 # trades a week in 2026, from wick/research/active_built.json and popular_results.json
    tested: dict[str, Any]
    second: str = ""            # a rule of a popular open source bot beside its own, see popular.py. Same bars
    second_text: str = ""
    changes: tuple[tuple[str, str], ...] = ()
    trend: bool = False         # its coins follow trend.py instead of the rules above
    short: bool = False         # and may be sold short

    @property
    def rules(self) -> tuple[str, ...]:
        return (self.rule, self.second) if self.second else (self.rule,)

    def rules_for(self, symbol: str) -> tuple[str, ...]:
        return (trend.NAME,) if self.trend and KIND[symbol] in COINLIKE else self.rules


def tested(years: str, growth: float, fall: float, hold: float | None, now: float, held: bool, note: str) -> dict[str, Any]:
    return {"years": years, "growth": growth, "fall": fall, "buy_and_hold": hold, "growth_2026": now, "held_up": held, "note": note}


SIMPLE = "Simple from the open source bot freqtrade: buys a strong rise (MACD positive and above its signal, upper band rising, 7 day RSI above 70) and sells when that RSI passes 80."
ADDED = (("2026-12-22T23:45:00Z", "A second strategy, taken from a popular open source bot, was added after a test"),)
ROBOTS = {
    "shiftforge": Robot("Shiftforge", "US shares", SHARES, "rsi2", "1d", False, "Buys a share after a short, sharp dip (2 day RSI below 10) and sells the bounce (above 65).", 2.1,
                        tested("2010 to 2022", 0.039, 0.21, 0.117, 0.056, True, "Tested on ten US industries. Holding shares grew more."),
                        "connors", "Connors RSI2 from the open source bot jesse: buys the same kind of dip only above the 200 day average, and sells above the 5 day average.", ADDED),
    "nightveil": Robot("Nightveil", "Currencies", PAIRS, "rsi2", "1d", True, "Buys a currency after a short, sharp dip (2 day RSI below 10) while it is above its 200 day average, and sells the bounce (above 65).", 0.8,
                       tested("2015 to 2022", -0.009, 0.09, -0.010, -0.023, False, "No currency rule earned its costs in the test. This one lost least of the active ones. Demo money only.")),
    "tux": Robot("Tux Terminal", "Crypto and US indices", (*CRYPTO, *INDICES), "ibs", "1d", True, "Buys when a day closes near its low while the price is above its 200 day average, and sells when a day closes near its high.", 3.7,
                 tested("2015 to 2022", 0.034, 0.32, None, -0.049, True, "The second strategy earned a little more in the test and made the deepest fall twice as deep. 2026 was a loss."),
                 "simple", SIMPLE, ADDED),
    "raster": Robot("Raster", "US share indices", tuple(INDICES), "ibs", "1d", False, "Buys a US index when a day closes near its low, and sells when a day closes near its high.", 1.9,
                    tested("2015 to 2022", 0.037, 0.17, 0.087, 0.064, True, "Holding the indices grew more and fell about twice as deep. Its first strategy alone earned 5.3% a year in the test and 4.7% in 2026."),
                    "simple", SIMPLE, ADDED),
    "keycap": Robot("Keycap Cat", "Crypto", CRYPTO, "break55", "4h", False, "Buys when a price reaches its highest point in 55 four hour bars, about nine days, and sells when it falls below its lowest of the last 20 bars.", 1.9,
                    tested("2021 to 2022", 0.361, 0.38, 0.737, -0.022, True, "A large gain in 2021 and 2022, a small loss in 2026. The loss limits, which the test left out, stop it earlier.")),
    "drake": Robot("Vault Drake", "Crypto", CRYPTO, "momentum", "4h", True, "Owns a coin while its price is higher than four days ago and above its average of the last 200 four hour bars, and sells when it is lower than four days ago.", 8.1,
                   tested("2021 to 2022", 0.489, 0.39, 0.737, -0.269, True, "A large gain in 2021 and 2022, a large loss in 2026. The loss limits, which the test left out, stop it earlier.")),
}

# With --coins trend: what changes for the robots that trade coins. Test figures from wick/research/cryptobot_robots.json.
_COINS = "Buys a coin when a four hour candle closes above the highest price of the 55 before it, while the last day closed above its 50 day average. The stop follows the best close at three average ranges and never moves back. 0.5% of the account is at risk in a trade."
_BOTH = tested("2021 to 2022", 0.18, 0.16, 0.737, 0.010, True, "Rules after the open crypto-bot, purchases only. The loss limits, which the test left out, stop it earlier.")
TREND: dict[str, dict[str, Any]] = {
    "keycap": dict(text=_COINS, week=2.0, tested=_BOTH), "drake": dict(text=_COINS, week=2.0, tested=_BOTH),
    "tux": dict(text=f"Coins: {_COINS} US indices: buys when a day closes near its low while the price is above its 200 day average, and sells when a day closes near its high.", week=3.5, second_text=f"For the indices only. {SIMPLE}",
                tested=tested("2015 to 2022", 0.069, 0.20, None, -0.009, True, "Coins by the rules of the open crypto-bot, indices as before. The loss limits, which the test left out, stop it earlier.")),
}
SHORT = False                                   # coins bought outright cannot be sold short
CHANGED = {"trend": "Coins now follow the trend rules after the open crypto-bot: breakout of 55 candles, 50 day average, a stop that follows", "own": "Coins are back on this robot's own rules"}


def robots(coins: str) -> dict[str, Robot]:
    return {k: replace(r, trend=True, short=SHORT, **TREND[k]) if coins == "trend" and k in TREND else r for k, r in ROBOTS.items()}


def iso(t: float | None) -> str | None:
    return None if t is None else datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds(s: str) -> float:
    return datetime.fromisoformat(s[:19] + "+00:00").timestamp()


# --- prices ---
def candles(rows: list[tuple[float, ...]]) -> Candles:
    a = np.array(sorted({r[0]: r for r in rows}.values()), float).reshape(-1, 6)
    return Candles(*a.T)


def again(get: Callable[[], bytes]) -> bytes:
    for wait in (2, 6, 0):
        try:
            return get()
        except OSError:
            if not wait:
                raise
            time.sleep(wait)
    raise AssertionError


def complete(b: Candles, now: float) -> Candles:
    """Without the running hour, which some sources send too."""
    return b.upto(int(np.searchsorted(b.t, now - HOUR, side="right")))


def crypto_hours(now: float) -> dict[str, Candles]:
    q = {"symbols": ",".join(CRYPTO), "timeframe": "1Hour", "start": iso(now - 235 * 86400), "limit": "10000"}
    rows: dict[str, list[tuple[float, ...]]] = {s: [] for s in CRYPTO}
    while True:
        m = json.loads(again(lambda: fetch(f"{ALPACA}v1beta3/crypto/us/bars?" + urllib.parse.urlencode(q))))
        for s, xs in (m.get("bars") or {}).items():
            rows[s] += [(seconds(x["t"]), x["o"], x["h"], x["l"], x["c"], 0.0) for x in xs]
        if not m.get("next_page_token"):
            return {s: complete(candles(r), now) for s, r in rows.items()}
        q["page_token"] = m["next_page_token"]


def oanda_hours(symbol: str) -> Candles:
    token = os.environ.get("OANDA_PRACTICE_TOKEN") or "proxy-injected"
    name = INDICES.get(symbol) or symbol.replace("/", "_")
    m = json.loads(again(lambda: fetch(f"https://api-fxpractice.oanda.com/v3/instruments/{name}/candles?granularity=H1&price=BA&count=5000", {"Authorization": f"Bearer {token}"})))
    rows = []
    for x in m["candles"]:
        if x["complete"]:
            b, a = ({k: float(v) for k, v in x[side].items()} for side in ("bid", "ask"))
            rows.append((seconds(x["time"]), *((a[k] + b[k]) / 2 for k in "ohlc"), max(a["o"] - b["o"], 0) / b["o"]))
    return candles(rows)


def share(symbol: str, minutes: int, now: float) -> Candles:
    m = json.loads(again(lambda: fetch("https://api.kraken.com/0/public/OHLC?" + urllib.parse.urlencode({"pair": f"{symbol}xUSD", "asset_class": "tokenized_asset", "interval": minutes}))))
    if m["error"]:
        raise ValueError(f"Kraken: {m['error']}")
    x = next(v for k, v in m["result"].items() if k != "last")
    day = [datetime.fromtimestamp(r[0], timezone.utc).weekday() for r in x]
    return candles([(float(r[0]), *map(float, r[1:5]), 0.0) for r, d in zip(x, day, strict=True) if d < 5 and r[0] + minutes * 60 <= now])


@dataclass
class Market:
    """Hourly prices, and for each hour the larger bar whose signal is carried out when that hour opens, or -1."""
    h: Candles
    act: np.ndarray
    sig: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]       # for each rule: buy, reason gone, distance of the stop
    ends: np.ndarray            # start of each larger bar
    big: Candles
    trend: tuple[np.ndarray, trend.Signals, Candles, Candles] | None = None     # coins: act, signals, candles of four hours, days


def prepare(r: Robot, symbol: str, h: Candles, daily: Candles | None = None) -> Market:
    k = KIND[symbol]
    if k == "stock":                                # signals of the finished day, carried out in the hour from 15:00 UTC, when New York is open in summer and winter
        big = daily
        act = np.where(h.t % 86400 == 15 * HOUR, np.searchsorted(big.t, h.t // 86400 * 86400) - 1, -1)
    else:
        big = active.group(h, r.size, k == "crypto")
        n = np.searchsorted(big.t, h.t, side="right") - 1
        act = np.where(big.t[n] == h.t, n - 1, -1)
    sig = {r.rule: active.signals(r.rule, big, r.size, r.up)} | ({r.second: popular.signals(r.second, big, r.size)} if r.second else {})
    return Market(h, act, sig, big.t, big, coin(h, r.short) if k in COINLIKE else None)


def coin(h: Candles, short: bool) -> tuple[np.ndarray, trend.Signals, Candles, Candles]:
    big, day = active.group(h, "4h", True), active.group(h, "1d", True)
    n = np.searchsorted(big.t, h.t, side="right") - 1
    return np.where(big.t[n] == h.t, n - 1, -1), trend.signals(big, day, short), big, day


def gather(now: float) -> tuple[dict[str, Any], dict[str, str]]:
    """Hourly prices of every market (and daily ones for shares), and what went wrong."""
    got: dict[str, Any] = {}
    bad: dict[str, str] = {}
    try:
        got |= {s: (c, None) for s, c in crypto_hours(now).items()}
    except (OSError, ValueError, KeyError) as e:
        bad |= dict.fromkeys(CRYPTO, f"Alpaca did not answer ({type(e).__name__})")
    for s in (*PAIRS, *INDICES):
        try:
            got[s] = (oanda_hours(s), None)
        except (OSError, ValueError, KeyError) as e:
            bad[s] = f"OANDA did not answer ({type(e).__name__})"
    for s in SHARES:
        try:
            got[s] = (share(s, 60, now), share(s, 1440, now))
            time.sleep(1)                           # Kraken allows about one request a second
        except (OSError, ValueError, KeyError, StopIteration) as e:
            bad[s] = f"Kraken did not answer ({type(e).__name__})"
    return got, bad


# --- the account of one robot ---
def result(symbol: str, buy: float, sell: float) -> float:
    """Result for each dollar used. A pair like USD/JPY pays in yen, which are changed back at the final price."""
    return 1 - buy / sell if symbol.startswith("USD/") else sell / buy - 1


def gain(p: dict[str, Any], symbol: str, start: float, end: float) -> float:
    """Result of a trade for each dollar used, long or short."""
    return 1 - end / start if p.get("side") == "SHORT" else result(symbol, start, end)


def night(p: dict[str, Any], symbol: str, at: float) -> float:
    """What it has cost to hold a trend trade until now."""
    return p["used"] * NIGHT.get(KIND[symbol], 0.0) * max(at - p["at"], 0) / YEAR if p.get("rule") == trend.NAME else 0.0


def worth(a: dict[str, Any], s: str) -> float:
    """What an open trade would bring now, after the costs of ending it."""
    p, (price, at) = a["open"][s], a["last"][s]
    way = -1 if p.get("side") == "SHORT" else 1
    return p["used"] * (1 + gain(p, s, p["buy"], price * (1 - way * SIDE[KIND[s]]))) - night(p, s, at)


def quantity(symbol: str, used: float, buy: float) -> float:
    return used if symbol.startswith("USD/") else used / buy


def fresh(now: float) -> dict[str, Any]:
    return {"started": now, "done": now, "cash": START, "open": {}, "closed": [], "costs": 0.0, "history": [[iso(now), START]], "peak": START, "day": "", "day_value": START, "blocked_until": 0.0, "fallen": None,
            "first": {}, "last": {}, "events": {}}


def value(a: dict[str, Any]) -> float:
    return a["cash"] + sum(worth(a, s) for s in a["open"])


def sell(a: dict[str, Any], s: str, at: float, price: float, gap: float, why: str) -> None:
    p = a["open"].pop(s)
    short = p.get("side") == "SHORT"
    got = price * (1 - (-1 if short else 1) * (SIDE[KIND[s]] + gap / 2))
    r = p["used"] * gain(p, s, p["buy"], got) - night(p, s, at)
    raw = p["used"] * gain(p, s, p["plain"], price)
    a["cash"] += p["used"] + r
    a["costs"] += raw - r
    a["events"][s] = ["WAIT", at, f"Short trade closed: {why}"] if short else ["SELL", at, why]
    a["closed"].append({"symbol": s, "bought_at": iso(p["at"]), "sold_at": iso(at), "qty": p["qty"], "buy": p["plain"], "sell": price, "result": round(r, 4), "costs": round(raw - r, 4), "why_in": p["why"], "why_out": why} | ({"side": "SHORT"} if short else {}))


def purchase(r: Robot, a: dict[str, Any], s: str, at: float, price: float, gap: float, dist: float, why: str, rule: str, way: int = 1, best: float | None = None) -> None:
    v = value(a)
    used = min(v * min(PART, (trend.RISK if rule == trend.NAME else RISK) * price / dist), a["cash"])
    if used < 0.02 * v:
        a["events"][s] = ["WAIT", at, "No free money for another trade"]
        return
    buy = price * (1 + way * (SIDE[KIND[s]] + gap / 2))
    a["cash"] -= used
    a["open"][s] = {"at": at, "used": used, "buy": buy, "plain": price, "qty": quantity(s, used, buy), "stop": price - dist, "why": why, "rule": rule}
    if best is not None:                            # a trend trade: its stop follows the best close
        a["open"][s] |= {"stop": best - way * dist, "best": best} | ({"side": "SHORT"} if way < 0 else {})
    a["events"][s] = ["BUY NOW", at, why] if way > 0 else ["SELL", at, f"Sold short: {why}"]


def follow(p: dict[str, Any], x: trend.Signals, i: int) -> None:
    """After each finished candle the stop moves behind the best close. It is never loosened."""
    way = -1 if p.get("side") == "SHORT" else 1
    p["best"] = way * max(way * p["best"], way * float(x.close[i]))
    p["stop"] = way * max(way * p["stop"], way * (p["best"] - way * float(x.dist[i])))


WHY = {"rsi2": ("Short, sharp dip", "It bounced back"), "ibs": ("The day closed near its low", "A day closed near its high"), "band": ("Below its usual range", "Back at its average"),
       "break55": ("New high of 55 bars", "Below its low of 20 bars"), "momentum": ("Higher than four days ago", "Lower than four days ago"),
       "connors": ("Dip in a rising share", "Above its 5 day average"), "simple": ("Strong rise", "The rise is overheated")}


def advance(r: Robot, a: dict[str, Any], ms: dict[str, Market], until: float) -> None:
    """Every completed hour since the last call, in the order of time. Exits come first, and nothing in here sees a later price."""
    hours = sorted({float(t) for m in ms.values() for t in m.h.t[(m.h.t >= a["done"]) & (m.h.t + HOUR <= until)]})
    at = {s: {float(t): j for j, t in enumerate(m.h.t)} for s, m in ms.items()}
    for t in hours:
        now = [(s, at[s][t]) for s in r.symbols if t in at[s]]
        for s, j in now:
            a["last"][s] = [float(ms[s].h.o[j]), t]
            a["first"].setdefault(s, float(ms[s].h.o[j]))
        day = iso(t)[:10]
        if a["day"] != day:
            a["day"], a["day_value"] = day, value(a)
        for s, j in now:                                                # sales at the opening price
            m, i = ms[s], int(ms[s].act[j])
            rule = a["open"].get(s, {}).get("rule", r.rule)              # a trade ends by the rule that began it
            if rule == trend.NAME:                                      # it ends by its stop alone
                i = int(m.trend[0][j])
                if i >= 0 and m.trend[1].end[i] > a["open"][s]["at"]:
                    follow(a["open"][s], m.trend[1], i)
            elif s in a["open"] and i >= 0 and m.sig[rule][1][i] and (m.ends[i] >= a["open"][s]["at"] or KIND[s] == "stock" and m.ends[i] + 86400 > a["open"][s]["at"]):
                sell(a, s, t, float(m.h.o[j]), float(m.h.gap[j]), WHY[rule][1])
        for s, j in now:                                                # purchases at the opening price
            m, i = ms[s], int(ms[s].act[j])
            if r.rules_for(s) == (trend.NAME,):
                begin(r, a, s, t, m, j)
                continue
            rule = next((k for k in r.rules if i >= 0 and m.sig[k][0][i]), "")
            if s not in a["open"] and rule:
                if a["fallen"] or t < a["blocked_until"]:
                    a["events"][s] = ["PAUSE", t, limit(a, t)]
                else:
                    purchase(r, a, s, t, float(m.h.o[j]), float(m.h.gap[j]), float(m.sig[rule][2][i]), WHY[rule][0], rule)
        for s, j in now:                                                # the stop inside the hour, then the hour's last price
            p, h = a["open"].get(s), ms[s].h
            if p and p.get("side") == "SHORT":
                if float(h.h[j]) >= p["stop"]:
                    sell(a, s, t, p["stop"] if p["at"] == t else max(float(h.o[j]), p["stop"]), float(h.gap[j]), "Protective stop")
            elif p:
                low = float(h.c[j] if KIND[s] == "stock" else h.l[j])     # single odd prints of a token must not end a trade in a share
                if low <= p["stop"]:
                    price = low if KIND[s] == "stock" else p["stop"] if p["at"] == t else min(float(h.o[j]), p["stop"])
                    sell(a, s, t, price, float(h.gap[j]), "Protective stop")
            a["last"][s] = [float(h.c[j]), t + HOUR]
        v = value(a)
        a["peak"] = max(a["peak"], v)
        if v <= a["day_value"] * (1 - DAILY) and t >= a["blocked_until"]:
            a["blocked_until"] = t + HOUR + 86400
        if not a["fallen"] and v <= a["peak"] * (1 - FALL):
            a["fallen"] = iso(t + HOUR)
        a["history"].append([iso(t + HOUR), round(v, 2)])
    a["done"] = max(a["done"], until)


def begin(r: Robot, a: dict[str, Any], s: str, t: float, m: Market, j: int) -> None:
    """A trend trade in a coin, if the candle that has just finished gave a signal. A signal that is an hour old or more is left out."""
    x, i = m.trend[1], int(m.trend[0][j])
    if s in a["open"] or i < 0 or not x.side[i] or t - x.end[i] >= HOUR:
        return
    if a["fallen"] or t < a["blocked_until"]:
        a["events"][s] = ["PAUSE", t, limit(a, t)]
    elif value(a) <= a["day_value"] * (1 - trend.DAILY):
        a["events"][s] = ["PAUSE", t, f"{trend.DAILY:.0%} lost today: no new coin trades until midnight UTC"]
    else:
        way = int(x.side[i])
        purchase(r, a, s, t, float(m.h.o[j]), float(m.h.gap[j]), float(x.dist[i]), "New high of 55 candles above the 50 day average" if way > 0 else "New low of 55 candles below the 50 day average", trend.NAME, way, float(x.close[i]))


def limit(a: dict[str, Any], t: float) -> str:
    if a["fallen"]:
        return "Fall limit reached: 10% below its best. Your word is needed to go on"
    return "Daily loss limit reached: no new trades for 24 hours" if t < a["blocked_until"] else ""


# --- what the page shows ---
def said(r: Robot, s: str, m: Market) -> str:
    if r.rules_for(s) != (trend.NAME,):
        return reading(r, m)
    n = int(m.trend[0].max(initial=-1)) + 1
    return trend.reading(m.trend[2].upto(n), m.trend[3], r.short)


def reading(r: Robot, m: Market) -> str:
    """Where the rules stand on the last finished bar, in one or two sentences."""
    i = int(m.act.max(initial=-1))
    c = m.big.c[:i + 1]
    if i < 200 or not r.second:
        return first(r, m)
    if r.second == "connors":
        more = f"Second strategy: it needs a price above the 200 day average, now {c[-1] / c[-200:].mean() - 1:+.1%}, and the same RSI at 10 or less."
    else:
        more = f"Second strategy: the 7 day RSI is {popular.rsi(c, 7)[-1]:.0f}. It buys a rise above 70."
    return f"{first(r, m)} {more}"


def first(r: Robot, m: Market) -> str:
    i = int(m.act.max(initial=-1))
    if i < 200:
        return "Not enough history yet"
    c, p = m.big.c[:i + 1], float(m.big.c[i])
    away = " It is also below its 200 day average, where this robot does not buy." if r.up and p <= c[-200:].mean() else ""
    if r.rule == "rsi2":
        return f"The 2 day RSI is {active.rsi2(c)[-1]:.0f}. It buys below 10.{away}"
    if r.rule == "ibs":
        low, high = float(m.big.l[i]), float(m.big.h[i])
        return f"The day closed at {100 * (p - low) / (high - low) if high > low else 50:.0f}% of its range. It buys below 20%.{away}"
    if r.rule == "band":
        low = c[-20:].mean() - 2 * c[-20:].std()
        return f"The price is {p / low - 1:.1%} above the lower band. It buys below the band."
    if r.rule == "break55":
        return f"The price is {1 - p / m.big.h[i - 55:i].max():.1%} below its high of 55 bars. It buys above it."
    old, avg = p / float(c[-25]) - 1, p / float(c[-200:].mean()) - 1
    return f"The price is {abs(old):.1%} {'higher' if old > 0 else 'lower'} than four days ago and {abs(avg):.1%} {'above' if avg > 0 else 'below'} its average. It buys when both are up."


def later(r: Robot, now: float) -> float:
    """When the next larger bar begins, and with it the next decision."""
    t = now // HOUR * HOUR + HOUR
    if r.trend:
        return now // trend.SPAN * trend.SPAN + trend.SPAN
    while True:
        d = datetime.fromtimestamp(t, timezone.utc)
        week = d.weekday() < 5
        if r.size == "4h" and d.hour % 4 == 0 and (week or KIND[r.symbols[0]] == "crypto"):
            return t
        ny = int(active.ny(np.array([t]))[0] // HOUR % 24)
        if r.size == "1d" and (KIND[r.symbols[0]] == "stock" and d.hour == 15 and week or KIND[r.symbols[0]] != "stock" and ny == 17 and d.weekday() != 4 and (week or d.weekday() == 6) or KIND[r.symbols[0]] == "crypto" and d.hour == 0):
            return t
        t += HOUR


def view(key: str, a: dict[str, Any], ms: dict[str, Market], now: float, problem: str, r: Robot | None = None) -> dict[str, Any]:
    r, stop = r or ROBOTS[key], limit(a, now)
    trades = []
    for s, p in a["open"].items():
        price = a["last"][s][0]
        x = worth(a, s) - p["used"]
        trades.append({"symbol": s, "qty": p["qty"], "bought_at": iso(p["at"]), "buy": p["plain"], "price": price, "stop": p["stop"], "value": round(p["used"] + x, 2), "result": round(x, 2), "why": p["why"]} | ({"side": "SHORT"} if p.get("side") == "SHORT" else {}))
    markets = []
    for s in r.symbols:
        m, e = ms.get(s), a["events"].get(s)
        if m is None or not len(m.h):
            continue
        recent = e and now - e[1] < 2 * HOUR
        if recent and e[0] in ("BUY NOW", "SELL"):
            word, why, at = e[0], e[2], e[1]
        elif s in a["open"]:
            word, why, at = "HOLD", "The reason for this trade still holds", a["open"][s]["at"]
        elif stop:
            word, why, at = "PAUSE", stop, now
        elif recent:
            word, why, at = e[0], e[2], e[1]
        else:
            word, why, at = "WAIT", said(r, s, m), float(m.h.t[-1]) + HOUR
        markets.append({"symbol": s, "price": float(m.h.c[-1]), "at": iso(float(m.h.t[-1]) + HOUR), "word": word, "why": why, "since": iso(at), "source": SOURCE[KIND[s]]})
    order = {"SELL": 0, "BUY NOW": 1, "PAUSE": 2, "HOLD": 3, "WAIT": 4}
    b = min(markets, key=lambda x: order[x["word"]], default=None)
    v = value(a)
    realized = sum(x["result"] for x in a["closed"])
    hold = [START * (1 + result(s, p, a["last"][s][0])) for s, p in a["first"].items()]
    return {"key": key, "name": r.name, "market": r.market, "symbols": list(r.symbols), "rule": r.text + (f" Second strategy: {r.second_text}" if r.second else ""), "changes": [{"at": t, "text": x} for t, x in (*r.changes, *a.get("changes", [])) if t > iso(a["started"])], "rule_since": a["changes"][-1][0] if a.get("changes") else iso(a["started"]), "start": START, "started_at": iso(a["started"]), "checked_until": iso(a["done"]), "next_check_at": iso(later(r, now)),
            "equity": round(v, 2), "cash": round(a["cash"], 2), "realized": round(realized, 2), "open_result": round(sum(x["result"] for x in trades), 2), "costs": round(a["costs"], 2),
            "trades_total": len(a["closed"]) + len(trades), "won": sum(x["result"] > 0 for x in a["closed"]), "last_price_at": max((x["at"] for x in markets), default=None),
            "source": ", ".join(dict.fromkeys(SOURCE[KIND[s]] for s in r.symbols)), "bottom": b and {"symbol": b["symbol"], "word": b["word"], "why": b["why"], "at": b["since"]},
            "how_sure": "Medium" if r.tested["held_up"] and r.tested["growth_2026"] > 0 else "Low", "trades_per_week": r.week, "cost_percent": {k: round(200 * c, 3) for k, c in SIDE.items() if k in {KIND[s] for s in r.symbols}},
            "tested": r.tested, "limit": stop, "problem": problem, "markets": markets, "open": trades, "closed": a["closed"][::-1], "history": a["history"], "hold": round(sum(hold) / len(hold), 2) if hold else START}


def save(f: Path, doc: Any) -> None:
    t = f.with_suffix(".new")
    t.write_text(json.dumps(doc, indent=1))
    os.replace(t, f)


def run(folder: Path, now: float, get: Callable[[float], tuple[dict[str, Any], dict[str, str]]] = gather, go_on: str = "", coins: str = "own") -> dict[str, Any]:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "state.json"
    state = json.loads(f.read_text()) if f.exists() else {k: fresh(now) for k in ROBOTS}
    if go_on:                                       # the owner has seen the fall and wants to continue. It is measured anew from here
        state[go_on]["fallen"], state[go_on]["peak"] = None, value(state[go_on])
    got, bad = get(now)
    until = (now - LATE) // HOUR * HOUR
    out = []
    for key, r in robots(coins).items():
        a = state[key]
        if key in TREND and a.get("coins", "own") != coins:         # results and open trades stay. The page shows since when the rules differ
            if a["done"] > a["started"]:
                a.setdefault("changes", []).append([iso(now), CHANGED[coins]])
            a["coins"] = coins
        ms = {s: prepare(r, s, *got[s]) for s in r.symbols if s in got and len(got[s][0])}
        missing = [s for s in r.symbols if s not in ms]
        problem = f"No prices for {', '.join(missing)}: {bad.get(missing[0], 'no answer')}. The robot catches up at the next run" if missing else ""
        if not missing and until > state[key]["done"]:
            advance(r, state[key], ms, until)
        out.append(view(key, state[key], ms, now, problem, r))
    doc = {"written_at": iso(now), "note": "Real prices, pretend money. No order is sent anywhere.", "every_hours": 1, "characters": out}
    save(f, state)
    save(folder / "six.json", doc)
    return doc


def main() -> int:
    p = argparse.ArgumentParser(prog="wick_companion.six", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--go-on", choices=list(ROBOTS), default="")
    p.add_argument("--coins", choices=("own", "trend"), default="own")
    a = p.parse_args()
    doc = run(a.dir, time.time(), go_on=a.go_on, coins=a.coins)
    for c in doc["characters"]:
        print(f"{c['name']:13} ${c['equity']:9.2f}  {len(c['open'])} open, {len(c['closed'])} closed  {c['bottom'] and c['bottom']['word']}  {c['problem']}")
    return 1 if any(c["problem"] for c in doc["characters"]) else 0


if __name__ == "__main__":
    sys.exit(main())

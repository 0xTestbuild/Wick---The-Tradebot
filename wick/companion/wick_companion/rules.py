"""What the bots' rules say about the last completed bar, in words. The rules themselves are in active.py and popular.py."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import active, popular
from .bots import Bot


@dataclass
class Bars:
    """Completed bars, oldest first. day is the ISO date, with the hour for bars of four hours."""
    day: list[str]
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray


@dataclass(frozen=True)
class Idea:
    buy: bool
    why: str                        # short enough for the robot's screen
    text: str
    stop: float = 0.0               # distance of the protective stop from the entry price
    rule: str = ""                  # the rule that buys


def say(p: float) -> str:
    """A price as people write it."""
    return f"{p:,.2f}" if p >= 100 else f"{p:.4f}"


def smooth(x: np.ndarray, alpha: float, n: int) -> np.ndarray:
    out, v, seen = np.full(len(x), np.nan), np.nan, 0
    for i, a in enumerate(x):
        if not np.isnan(a):
            v = a if np.isnan(v) else alpha * a + (1 - alpha) * v
            seen += 1
        if seen >= n:
            out[i] = v
    return out


def ema(x: np.ndarray, n: int) -> np.ndarray:
    return smooth(x, 2 / (n + 1), n)


def wilder(x: np.ndarray, n: int) -> np.ndarray:
    return smooth(x, 1 / n, n)


def true_range(b: Bars) -> np.ndarray:
    pc = np.r_[np.nan, b.c[:-1]]
    return np.fmax(b.h - b.l, np.fmax(np.abs(b.h - pc), np.abs(b.l - pc)))


def adx(b: Bars, n: int = 14) -> np.ndarray:
    up, dn = np.diff(b.h, prepend=np.nan), -np.diff(b.l, prepend=np.nan)
    atr = wilder(true_range(b), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        p = 100 * wilder(np.where((up > dn) & (up > 0), up, 0.0), n) / atr
        m = 100 * wilder(np.where((dn > up) & (dn > 0), dn, 0.0), n) / atr
        dx = 100 * np.abs(p - m) / (p + m)
    return wilder(np.nan_to_num(dx, nan=0.0), n)


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=np.nan)
    up, dn = wilder(np.where(d > 0, d, 0.0), n), wilder(np.where(d < 0, -d, 0.0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(dn == 0, np.where(up == 0, 50.0, 100.0), 100 - 100 / (1 + up / dn))


NEED = 201                          # completed bars that the rules need
WHY = {"rsi2": ("Short, sharp dip", "The price bounced back"), "ibs": ("Closed near its low", "A day closed near its high"), "break55": ("New high of 55 bars", "The price fell below its low of 20 bars"),
       "momentum": ("Higher than four days ago", "The price is lower than four days ago"), "connors": ("Dip in a rising price", "The price is above its 5 day average"), "simple": ("Strong rise", "The rise is overheated")}


def candles(b: Bars) -> active.Candles:
    """For these rules a bar opens where the last one closed."""
    return active.Candles(np.zeros(len(b.c)), np.r_[b.c[0], b.c[:-1]], b.h, b.l, b.c, np.zeros(len(b.c)))


def signals(bot: Bot, name: str, b: Bars) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every bar: does this rule buy, is its reason gone, and how far away is the stop."""
    x = candles(b)
    buy, leave, stop = popular.signals(name, x, bot.size) if name in popular.SOURCES else active.signals(name, x, bot.size, bot.above200)
    if b.h is b.l or np.array_equal(b.h, b.l):
        stop = 2 * stop             # one price a day has no high and low. A day's range is usually about twice the move from close to close
    return buy, leave, stop


def look(bot: Bot, b: Bars) -> Idea:
    """Would one of the bot's rules buy now? Its own rule comes first."""
    if len(b.c) < NEED:
        return Idea(False, "Not enough history", f"The rule needs {NEED} completed bars and has {len(b.c)}.")
    nums = " ".join(reading(bot, k, b) for k in bot.rules)
    for k in bot.rules:
        buy, _, stop = signals(bot, k, b)
        if buy[-1]:
            return Idea(True, WHY[k][0], nums, float(stop[-1]), k)
    if bot.above200 and b.c[-1] <= b.c[-200:].mean():
        return Idea(False, f"Below its 200 {'hour' if bot.size == '1h' else 'day'} average", nums)
    return Idea(False, {"rsi2": "No sharp dip", "ibs": "Did not close near its low", "break55": "No new high", "momentum": "No up trend"}[bot.rule], nums)


def reading(bot: Bot, name: str, b: Bars) -> str:
    """Where a rule stands, in one sentence."""
    c, p, unit = b.c, float(b.c[-1]), "hour" if bot.size == "1h" else "day"
    low = f" It is below its 200 {unit} average ({say(float(c[-200:].mean()))}), where this rule does not buy." if name == bot.rule and bot.above200 and p <= c[-200:].mean() else ""
    if name == "rsi2":
        return f"2 {unit} RSI {active.rsi2(c)[-1]:.0f}, it buys below 10.{low}"
    if name == "ibs":
        w = float(b.h[-1] - b.l[-1])
        return f"The day closed at {100 * (p - b.l[-1]) / w if w > 0 else 50:.0f}% of its range, it buys below 20%.{low}"
    if name == "break55":
        return f"Price {say(p)}, highest price of the 55 bars before {say(float(b.h[-56:-1].max()))}."
    if name == "momentum":
        return f"Price {say(p)}, four days ago {say(float(c[-25]))}, average of 200 bars {say(float(c[-200:].mean()))}."
    if name == "connors":
        return f"jesse's rule: price {say(p)}, 200 day average {say(float(c[-200:].mean()))}, and the same RSI at 10 or less."
    return f"freqtrade's rule: 7 day RSI {popular.rsi(c, 7)[-1]:.0f}, it buys a rise above 70."


def broken(bot: Bot, b: Bars, name: str = "") -> str:
    """Why the reason for an open trade is gone, or an empty text. A trade ends by the rule that began it."""
    name = name if name in WHY else bot.rule
    return WHY[name][1] if signals(bot, name, b)[1][-1] else ""

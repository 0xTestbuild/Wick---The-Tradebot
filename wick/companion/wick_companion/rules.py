"""The trading rules on completed daily prices. Formulas as in Horizon Lab; a test compares both."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bots import Bot
from .forecast import Check


@dataclass
class Bars:
    """Completed days, oldest first. day is the ISO date."""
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


def months(b: Bars, today: str) -> np.ndarray:
    """Last price of each completed month."""
    last: dict[str, float] = {}
    for d, c in zip(b.day, b.c):
        last[d[:7]] = c
    last.pop(today[:7], None)
    return np.array(list(last.values()))


def need(bot: Bot) -> int:
    """Completed days that the rule needs."""
    return 200 if bot.above200 else 120


def look(bot: Bot, b: Bars, ai: Check, cost: float, today: str) -> Idea:
    """Would the rule buy now? cost is the price of buying and selling once, as a fraction."""
    c = b.c
    if len(c) < need(bot):
        return Idea(False, "Not enough history", f"The rule needs {need(bot)} days and has {len(c)}.")
    x = rule(bot, b, ai, cost, today)
    if x.buy and bot.above200 and c[-1] <= (m := c[-200:].mean()):
        return Idea(False, "Below its 200 day average", f"{x.text} 200 day average {say(m)}. The bot stays in cash.")
    return x


def rule(bot: Bot, b: Bars, ai: Check, cost: float, today: str) -> Idea:
    c = b.c
    atr = wilder(true_range(b), 14)[-1] if bot.rule != "monthly" else float(np.nanmean(true_range(b)[-20:]))
    stop = float(bot.stop_atr * atr)
    p = c[-1]
    if bot.rule == "trend":
        f, s, x = ema(c, 20)[-1], ema(c, 60)[-1], adx(b)[-1]
        nums = f"20 day average {say(f)}, 60 day average {say(s)}, trend strength {x:.0f}."
        if x < 20:
            return Idea(False, "Trend is too weak", "Trend strength is below 20. " + nums)
        if not (f > s and p > f):
            return Idea(False, "Price is not in an up trend", nums)
        return Idea(True, "Strong up trend", nums, stop)
    if bot.rule == "stretched":
        mid, sd, r = c[-20:].mean(), c[-20:].std(), rsi(c)[-1]
        nums = f"RSI {r:.0f}, price {say(p)}, lower band {say(mid - 2 * sd)}."
        return Idea(True, "Price is stretched down", nums, stop) if r <= 30 and p < mid - 2 * sd else Idea(False, "Price is not stretched", nums)
    if bot.rule == "breakout":
        top = b.h[-56:-1].max()
        nums = f"Price {say(p)}, highest price of the 55 days before {say(top)}."
        return Idea(True, "New 55 day high", nums, stop) if p > top else Idea(False, "No new high", nums)
    if bot.rule == "monthly":
        m = months(b, today)
        if len(m) < 10:
            return Idea(False, "Not enough history", "The rule needs 10 completed months.")
        nums = f"Last month {say(m[-1])}, 10 month average {say(m[-10:].mean())}."
        return Idea(True, "Above its 10 month average", nums, stop) if m[-1] > m[-10:].mean() else Idea(False, "Below its 10 month average", nums)
    if bot.rule == "simple":
        z = c[-50:].mean()
        move = float(np.abs(c[5:] / c[:-5] - 1)[-60:].mean())
        nums = f"Price {say(p)}, 50 day average {say(z)}. A usual five day move is {move:.2%}, buying and selling costs {cost:.2%}."
        if move < 5 * cost:
            return Idea(False, "Fees would eat the gain", nums)
        return Idea(True, "Simple up trend", nums, stop) if p > z else Idea(False, "No up trend", nums)
    if bot.rule == "forecast":
        if not ai.ready:
            return Idea(False, "AI has too little data", ai.text)
        mid = c[-20:].mean()
        nums = f"Price {say(p)}, 20 day average {say(mid)}. AI forecast for the next day {ai.forecast:+.2%}. {ai.text}."
        if p <= mid:
            return Idea(False, "Below its 20 day average", nums)
        if not ai.leads:
            return Idea(False, "AI has not earned trust", nums)
        return Idea(True, "Up trend, and the AI agrees", nums, stop) if ai.forecast > 0 else Idea(False, "AI forecast is not up", nums)
    raise KeyError(bot.rule)


def broken(bot: Bot, b: Bars, ai: Check, today: str) -> str:
    """Why the reason for an open trade is gone, or an empty text."""
    c = b.c
    if bot.rule == "trend":
        return "The 20 day average fell below the 60 day average" if ema(c, 20)[-1] < ema(c, 60)[-1] else ""
    if bot.rule == "stretched":
        return "The price is back at its average" if c[-1] >= c[-20:].mean() else ""
    if bot.rule == "breakout":
        return "The price fell below its 20 day low" if c[-1] < b.l[-21:-1].min() else ""
    if bot.rule == "monthly":
        m = months(b, today)
        return "A month closed below the 10 month average" if len(m) >= 10 and m[-1] < m[-10:].mean() else ""
    if bot.rule == "simple":
        return "The price fell below its 50 day average" if c[-1] < c[-50:].mean() else ""
    return "The price fell below its 20 day average" if c[-1] < c[-20:].mean() else ""

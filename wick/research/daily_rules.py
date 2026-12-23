"""The daily rules that the bots had until 2026-12-22, kept so that bots_test.py can make its results again."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from wick_companion.forecast import Check
from wick_companion.rules import Bars, Idea, adx, ema, rsi, say, true_range, wilder  # noqa: F401


@dataclass(frozen=True)
class Bot:
    key: str
    name: str
    line: str
    symbols: tuple[str, ...]
    rule: str
    rule_text: str
    horizon: str                    # SHORT, MID or LONG
    days: int                       # planned holding time
    extra_days: int                 # one possible extension
    stop_atr: float                 # distance of the protective stop in average daily ranges
    accent: str
    above200: bool = False          # buys only above the 200 day average, otherwise stays in cash
    review: bool = False            # the planned date is a check: the trade goes on while its rule holds


BOTS = {b.key: b for b in (
    Bot("shiftforge", "Shiftforge", "Pit crew chief. Likes a trend that is already moving.", ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"), "trend",
        "Buys when the 20 day average is above the 60 day average, the price is above both, and the trend is strong enough (ADX 20 or more).", "MID", 30, 7, 3, "#e8721c"),
    Bot("nightveil", "Nightveil", "Patient night watch. Waits for a stretched price.", ("EUR/USD", "GBP/USD", "AUD/USD"), "stretched",
        "Buys when the price fell unusually far: RSI 30 or less and below its lower Bollinger Band, but still above its 200 day average. Otherwise it stays in cash, which is most of the time. Leaves when the price is back at its 20 day average.", "SHORT", 7, 2, 3, "#a070ff", True, True),
    Bot("tux", "Tux Terminal", "Cheerful scientist. Shows the working and the mistakes.", ("BTC/USD", "ETH/USD", "EUR/USD"), "monthly",
        "Buys when the last month closed above its 10 month average, unless the AI check objects. Leaves after a month that closed below it.", "LONG", 365, 30, 6, "#f5b820", False, True),
    Bot("raster", "Raster", "1987 floor veteran. Thinks in months.", ("SPY",), "monthly",
        "Buys the whole market when the last month closed above its 10 month average. Leaves after a month that closed below it.", "LONG", 365, 30, 6, "#50ff70"),
    Bot("keycap", "Keycap Cat", "Kind coach. Fees first, then the simplest trend.", ("BTC/USD", "EUR/USD", "GBP/USD"), "simple",
        "Buys when the price is above its 50 day average and its 200 day average, but only if a usual five day move is at least five times the costs. Leaves below the 50 day average.", "MID", 30, 7, 3, "#c8a8ff", True, True),
    Bot("drake", "Vault Drake", "Grumpy hoarder. Buys rarely and guards the pile.", ("BTC/USD", "ETH/USD", "SOL/USD"), "breakout",
        "Buys when the price closes above its highest price of the last 55 days. Leaves when it closes below the lowest price of the last 20 days.", "MID", 30, 7, 3, "#e0a030"),
)}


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
    return "The price fell below its 50 day average" if c[-1] < c[-50:].mean() else ""

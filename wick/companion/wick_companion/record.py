"""What a bot's rule did in the past on one market, after costs: the only basis for "how sure" the bot is.

It walks through the same daily prices that the app downloaded. Each trade opens and closes at the closing price of the day after
its signal. It is a count of the past, not a forecast, and it says nothing about sizes or the loss limits.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from . import forecast, rules
from .bots import Bot

ENOUGH = 20                         # fewer trades than this never count as more than "Low"


@dataclass(frozen=True)
class Record:
    trades: int = 0
    gained: int = 0                 # trades that made money after costs
    average: float = 0.0            # average result of a trade after costs, as a fraction
    since: str = ""
    sure: str = "Low"               # Low or Medium. Never more: past trades do not promise the next one

    @property
    def text(self) -> str:
        if not self.trades:
            return "This rule has made no finished trade here yet, so nothing supports it"
        return f"Since {self.since[:4]} this rule made {self.trades} trade{'s' if self.trades > 1 else ''} here. {self.gained} gained after costs. The average result was {self.average:+.1%}"


def mean(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        s = np.cumsum(np.r_[0, x])
        out[n - 1:] = (s[n:] - s[:-n]) / n
    return out


def extreme(x: np.ndarray, n: int, f) -> np.ndarray:
    """Highest or lowest of the n days before each day."""
    out = np.full(len(x), np.nan)
    out[n:] = f(np.lib.stride_tricks.sliding_window_view(x, n)[:-1], axis=1)
    return out


def months(b: rules.Bars) -> tuple[np.ndarray, np.ndarray]:
    """Buy and leave signals of the 10 month rule from the months completed before each day's end."""
    buy, leave, done, up = np.zeros(len(b.c), bool), np.zeros(len(b.c), bool), [], None
    for i in range(1, len(b.c)):
        if b.day[i][:7] != b.day[i - 1][:7]:
            done.append(b.c[i - 1])
            if len(done) >= 10:
                m = np.mean(done[-10:])
                up = True if done[-1] > m else False if done[-1] < m else None
        buy[i], leave[i] = up is True, up is False
    return buy, leave


def brain(c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The AI forecast on each past day and whether it had earned trust by then. Retrained every 21 days, on earlier days only."""
    n, first = len(c), 199 + forecast.MIN_TRAIN + 1
    f, lead = np.full(n, np.nan), np.zeros(n, bool)
    if n <= first + forecast.TEST + 1:
        return f, lead
    x, y = forecast.features(c), np.r_[c[1:] / c[:-1] - 1, np.nan]
    for a in range(first, n, forecast.REFIT):
        f[a:a + forecast.REFIT] = forecast.use(forecast.fit(x[199:a], y[199:a]), x[a:a + forecast.REFIT])
    miss, plain = mean(np.nan_to_num(np.abs(f - y)), forecast.TEST), mean(np.nan_to_num(np.abs(y)), forecast.TEST)
    k = first + forecast.TEST
    lead[k + 1:] = miss[k:-1] < 0.995 * plain[k:-1]
    return f, lead


def signals(bot: Bot, b: rules.Bars, cost: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every day: would the rule buy, is its reason gone, and how far away is the stop. Equal to rules.look and rules.broken, which a test checks."""
    c, tr = b.c, rules.true_range(b)
    tr[0] = np.nan
    stop = bot.stop_atr * (rules.wilder(tr, 14) if bot.rule != "monthly" else mean(np.nan_to_num(tr), 20))
    if bot.rule == "trend":
        f, s, x = rules.ema(c, 20), rules.ema(c, 60), rules.adx(b)
        buy, leave = (x >= 20) & (f > s) & (c > f), f < s
    elif bot.rule == "stretched":
        mid = mean(c, 20)
        sd = np.r_[np.full(19, np.nan), np.lib.stride_tricks.sliding_window_view(c, 20).std(axis=1)]
        buy, leave = (rules.rsi(c) <= 30) & (c < mid - 2 * sd), c >= mid
    elif bot.rule == "breakout":
        buy, leave = c > extreme(b.h, 55, np.max), c < extreme(b.l, 20, np.min)
    elif bot.rule == "monthly":
        buy, leave = months(b)
    elif bot.rule == "simple":
        z, usual = mean(c, 50), np.full(len(c), np.nan)
        usual[64:] = mean(np.abs(c[5:] / c[:-5] - 1), 60)[59:]
        buy, leave = (c > z) & (usual >= 5 * cost), c < z
    else:
        mid, (ai, lead) = mean(c, 20), brain(c)
        buy, leave = (c > mid) & lead & (ai > 0), c < mid
    ok = np.arange(len(c)) >= rules.need(bot) - 1
    if bot.above200:
        ok &= c > mean(c, 200)
    return buy & ok, leave, stop


def past(bot: Bot, b: rules.Bars, cost: float) -> Record:
    if len(b.c) < 260:
        return Record()
    buy, leave, dist = signals(bot, b, cost)
    days = [date.fromisoformat(d).toordinal() for d in b.day]
    out, entry, stop, due, longer = [], None, 0.0, 0, False
    for i in range(1, len(b.c)):
        k = i - 1
        if entry is None:
            if buy[k]:
                entry, stop, due, longer = b.c[i], b.c[i] - dist[k], days[i] + bot.days, False
            continue
        end = b.c[k] <= stop or leave[k]
        if not end and not bot.review and days[i] >= due:
            if buy[k] and not longer:
                due, longer = due + bot.extra_days, True
            else:
                end = True
        if end:
            out.append(b.c[i] / entry - 1 - cost)
            entry = None
    if not out:
        return Record(since=b.day[0])
    r = np.array(out)
    clear = len(r) >= ENOUGH and r.mean() > 1.28 * r.std(ddof=1) / np.sqrt(len(r))         # the gain is larger than what luck often gives (one in ten)
    return Record(len(r), int((r > 0).sum()), float(r.mean()), b.day[0], "Medium" if clear else "Low")

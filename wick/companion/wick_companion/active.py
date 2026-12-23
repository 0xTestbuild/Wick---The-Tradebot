"""The active rules: they look at completed bars of one hour, four hours or a day and trade more often than the daily ones.

The same functions serve the test on past prices (wick/research/active_test.py) and the running robots, so that what was tested is what runs.
Every signal at bar i uses bars up to and including i. It is carried out at the opening price of the next bar.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np

NY = ZoneInfo("America/New_York")
HOUR = 3600


@dataclass
class Candles:
    """Completed bars, oldest first. t is the start in seconds since 1970, gap the difference of ask and bid at the opening as a part of the price."""
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    gap: np.ndarray

    def __len__(self) -> int:
        return len(self.t)

    def upto(self, n: int) -> Candles:
        return Candles(*(getattr(self, k)[:n] for k in ("t", "o", "h", "l", "c", "gap")))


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


def ny(t: np.ndarray) -> np.ndarray:
    """New York's wall clock in seconds since 1970."""
    days = (t // 86400).astype(int)
    out = np.empty(len(t))
    for d in np.unique(days):
        m = days == d
        a, b = (datetime.fromtimestamp(d * 86400 + x, timezone.utc).astimezone(NY).utcoffset().total_seconds() for x in (0, 86399))
        shift = np.where(t[m] - d * 86400 >= (7 if b > a else 6) * HOUR, b, a)         # clocks change at 07:00 UTC in spring, 06:00 in autumn
        out[m] = t[m] + shift
    return out


def bucket(t: np.ndarray, size: str, always_open: bool) -> np.ndarray:
    """The bar that each hour belongs to. Days end at midnight UTC for crypto and at 17:00 New York for the other markets."""
    if size == "4h":
        return t // (4 * HOUR)
    return t // 86400 if always_open else (ny(t) + 7 * HOUR) // 86400


def group(b: Candles, size: str, always_open: bool) -> Candles:
    """Larger bars from hourly ones."""
    if size == "1h" or not len(b):
        return b
    k = bucket(b.t, size, always_open)
    first = np.r_[0, np.flatnonzero(np.diff(k)) + 1]
    last = np.r_[first[1:] - 1, len(b) - 1]
    return Candles(b.t[first], b.o[first], np.maximum.reduceat(b.h, first), np.minimum.reduceat(b.l, first), b.c[last], b.gap[first])


def atr(b: Candles, n: int = 14) -> np.ndarray:
    pc = np.r_[b.o[0], b.c[:-1]]
    return mean(np.maximum(b.h, pc) - np.minimum(b.l, pc), n)


def rsi2(c: np.ndarray) -> np.ndarray:
    """RSI of two bars with Wilder's smoothing."""
    d = np.diff(c, prepend=c[0])
    up = dn = 0.0
    out = np.empty(len(c))
    for i, x in enumerate(d.tolist()):
        up, dn = (up + max(x, 0.0)) / 2, (dn + max(-x, 0.0)) / 2
        out[i] = 50.0 if up + dn == 0 else 100 * up / (up + dn)
    return out


def ema(c: np.ndarray, n: int) -> np.ndarray:
    a, v = 2 / (n + 1), float(c[0])
    out = np.empty(len(c))
    for i, x in enumerate(c.tolist()):
        v += a * (x - v)
        out[i] = v
    return out


RULES = ("rsi2", "ibs", "band", "break20", "break55", "ema", "momentum", "night", "quiet")


def signals(rule: str, b: Candles, size: str, up: bool = False, day: Candles | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every bar: does the rule buy, is its reason gone, and how far below the purchase price is the stop. up: buys only above the 200 bar average."""
    c, n = b.c, len(b)
    stop = atr(b) * (3 if size == "1d" else 4)
    warm = 200
    if rule == "rsi2":
        r = rsi2(c)
        buy, leave = r < 10, r > 65
    elif rule == "ibs":
        w = b.h - b.l
        x = np.where(w > 0, (c - b.l) / np.where(w > 0, w, 1), 0.5)
        buy, leave = x < 0.2, x > 0.8
    elif rule in ("band", "quiet"):
        m = mean(c, 20)
        sd = np.sqrt(np.maximum(mean((c - c[0]) ** 2, 20) - (m - c[0]) ** 2, 0))
        buy, leave = c < m - 2 * sd, c >= m
        if rule == "quiet":
            hour = ny(b.t + HOUR) // HOUR % 24                      # when the order would go out
            buy = buy & ((hour >= 17) | (hour < 2))
    elif rule in ("break20", "break55"):
        k = int(rule[5:])
        buy, leave = c > extreme(b.h, k, np.max), c < extreme(b.l, {20: 10, 55: 20}[k], np.min)
    elif rule == "ema":
        f, s = ema(c, 10), ema(c, 30)
        buy, leave = (f > s) & (c > f), f < s
    elif rule == "momentum":
        old = np.r_[np.full(24, np.nan), c[:-24]]
        buy, leave, up = c > old, c < old, True
    elif rule == "night":
        end = ny(b.t + HOUR) // HOUR % 24
        buy, leave = end == 16, end == 9
        k = np.searchsorted(day.t, b.t, side="right") - 2           # the last day that was complete when the bar ended
        ok = k >= 199
        stop = np.where(ok, 3 * atr(day)[np.maximum(k, 0)], np.nan)
        buy = buy & ok & ((c > mean(day.c, 200)[np.maximum(k, 0)]) if up else True)
        up, warm = False, 0
    else:
        raise KeyError(rule)
    ok = np.arange(n) >= warm
    if up:
        ok &= c > mean(c, 200)
    return buy & ok & (stop > 0), leave, stop

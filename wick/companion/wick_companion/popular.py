"""Buy and sell rules of popular open source trading bots, written again from their published code with the settings that they ship.

Sources and licences are in SOURCES and in wick/docs/ACTIVITY.md. Only purchases are used. Size and stop are Wick's own, and the
originals' timed profit targets are left out, so results here say nothing about the original bots.
Every signal at bar i uses bars up to and including i. It is carried out at the opening price of the next bar.
"""
from __future__ import annotations

import numpy as np

from .active import Candles, atr, ema, rsi2
from .record import extreme, mean

FT, VN, QT, GK, JS = ("freqtrade-strategies (GPL-3.0)", "vnpy_ctastrategy (MIT, Copyright (c) 2015-present, Xiaoyou Chen)", "quant-trading by je-suis-tm (Apache-2.0)",
                      "gekko (MIT, Copyright (c) 2014-2017 Mike van Rossum)", "jesse example-strategies (MIT, Copyright (c) 2020 jesse-ai)")
SOURCES = {"average": ("AverageStrategy", FT), "supertrend": ("Supertrend", FT), "bbandrsi": ("BbandRsi", FT), "adxmomentum": ("ADXMomentum", FT), "awesomemacd": ("AwesomeMacd", FT),
           "hlhb": ("hlhb", FT), "cluc": ("ClucMay72018", FT), "cofibit": ("CofiBitStrategy", FT), "simple": ("Simple", FT), "tdsequential": ("TDSequentialStrategy", FT),
           "strategy001": ("Strategy001", FT), "sample": ("SampleStrategy", "freqtrade (GPL-3.0)"), "doublema": ("DoubleMa", VN), "turtle": ("TurtleSignal", VN),
           "macdosc": ("MACD oscillator", QT), "sar": ("Parabolic SAR", QT), "ppo": ("PPO", GK), "rsi3070": ("RSI", GK), "connors": ("RSI2", JS), "donchian": ("Donchian", JS), "golden": ("SMACrossover", JS)}
CLOSES = ("average", "simple", "doublema", "macdosc", "ppo", "rsi3070", "connors", "golden")       # these need closing prices only


def before(x: np.ndarray, k: int = 1) -> np.ndarray:
    return np.r_[np.full(k, np.nan), x[:-k]]


def over(a: np.ndarray, b: np.ndarray | float) -> np.ndarray:
    """a crosses above b on this bar."""
    b = np.broadcast_to(np.asarray(b, float), a.shape)
    return (a > b) & (before(a) <= before(b))


def wilder(x: np.ndarray, n: int) -> np.ndarray:
    v, out = float(x[0]), np.empty(len(x))
    for i, y in enumerate(x.tolist()):
        v += (y - v) / n
        out[i] = v
    return out


def rsi(c: np.ndarray, n: int) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up, dn = wilder(np.maximum(d, 0), n), wilder(np.maximum(-d, 0), n)
    s = up + dn
    return np.where(s > 0, 100 * up / np.where(s > 0, s, 1), 50.0)


def ranges(b: Candles) -> np.ndarray:
    pc = np.r_[b.c[0], b.c[:-1]]
    return np.maximum(b.h, pc) - np.minimum(b.l, pc)


def di(b: Candles, n: int) -> tuple[np.ndarray, np.ndarray]:
    up, dn = np.diff(b.h, prepend=b.h[0]), -np.diff(b.l, prepend=b.l[0])
    r = wilder(ranges(b), n)
    r = np.where(r > 0, r, np.inf)
    return 100 * wilder(np.where((up > dn) & (up > 0), up, 0.0), n) / r, 100 * wilder(np.where((dn > up) & (dn > 0), dn, 0.0), n) / r


def adx(b: Candles, n: int = 14) -> np.ndarray:
    p, m = di(b, n)
    return wilder(100 * np.abs(p - m) / np.where(p + m > 0, p + m, 1), n)


def band(x: np.ndarray, n: int, k: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    m = mean(x, n)
    sd = np.sqrt(np.maximum(mean((x - x[0]) ** 2, n) - (m - x[0]) ** 2, 0))
    return m - k * sd, m, m + k * sd


def macd(c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    m = ema(c, 12) - ema(c, 26)
    return m, ema(m, 9)


def tema(c: np.ndarray, n: int) -> np.ndarray:
    a = ema(c, n)
    b = ema(a, n)
    return 3 * a - 3 * b + ema(b, n)


def fast(b: Candles, n: int = 5, d: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Fast stochastic. extreme() leaves out the current bar, the stochastic takes it in."""
    hi, lo = np.fmax(extreme(b.h, n - 1, np.max), b.h), np.fmin(extreme(b.l, n - 1, np.min), b.l)
    w = hi - lo
    k = np.where(w > 0, 100 * (b.c - lo) / np.where(w > 0, w, 1), 50.0)
    return k, mean(k, d)


def supertrend(b: Candles, n: int, k: float) -> np.ndarray:
    """True while the Supertrend of n bars and k ranges points up."""
    r, mid = wilder(ranges(b), n), (b.h + b.l) / 2
    hi, lo, c = (mid + k * r).tolist(), (mid - k * r).tolist(), b.c.tolist()
    out, u, d, up = np.zeros(len(c), bool), hi[0], lo[0], False
    for i in range(1, len(c)):
        u = hi[i] if hi[i] < u or c[i - 1] > u else u
        d = lo[i] if lo[i] > d or c[i - 1] < d else d
        up = c[i] >= d if up else c[i] > u
        out[i] = up
    return out


def sar(b: Candles) -> np.ndarray:
    """Parabolic SAR with steps of 0.02 up to 0.2."""
    h, l = b.h.tolist(), b.l.tolist()
    out = np.empty(len(h))
    up, s, ep, a = True, l[0], h[0], 0.02
    out[0] = s
    for i in range(1, len(h)):
        s += a * (ep - s)
        if up:
            s = min(s, l[i - 1], l[max(i - 2, 0)])
            if l[i] < s:
                up, s, ep, a = False, ep, l[i], 0.02
            elif h[i] > ep:
                ep, a = h[i], min(a + 0.02, 0.2)
        else:
            s = max(s, h[i - 1], h[max(i - 2, 0)])
            if h[i] > s:
                up, s, ep, a = True, ep, h[i], 0.02
            elif l[i] < ep:
                ep, a = l[i], min(a + 0.02, 0.2)
        out[i] = s
    return out


def run(x: np.ndarray) -> np.ndarray:
    """How many bars in a row a condition has held."""
    n, out = 0, np.zeros(len(x), int)
    for i, y in enumerate(x.tolist()):
        n = n + 1 if y else 0
        out[i] = n
    return out


def heikin(b: Candles) -> tuple[np.ndarray, np.ndarray]:
    c = (b.o + b.h + b.l + b.c) / 4
    o = np.empty(len(c))
    v = o[0] = (b.o[0] + b.c[0]) / 2
    for i in range(1, len(c)):
        v = o[i] = (v + c[i - 1]) / 2
    return o, c


def rule(name: str, b: Candles) -> tuple[np.ndarray, np.ndarray]:
    """Buy and sell signals of one strategy."""
    c = b.c
    typical = (b.h + b.l + c) / 3
    if name == "average":
        a, z = ema(c, 8), ema(c, 21)
        return over(a, z), over(z, a)
    if name == "supertrend":
        s = [supertrend(b, n, k) for n, k in ((8, 4), (9, 7), (8, 1), (16, 1), (18, 3), (18, 6))]
        return s[0] & s[1] & s[2], ~s[3] & ~s[4] & ~s[5]
    if name == "bbandrsi":
        r = rsi(c, 14)
        return (r < 30) & (c < band(typical, 20, 2)[0]), r > 70
    if name == "adxmomentum":
        a, (p, m), old = adx(b), di(b, 25), before(c, 14)
        return (a > 25) & (c > old) & (p > 25) & (p > m), (a > 25) & (c < old) & (m > 25) & (p < m)
    if name == "awesomemacd":
        mid, m = (b.h + b.l) / 2, macd(c)[0]
        ao = mean(mid, 5) - mean(mid, 34)
        return (m > 0) & (ao > 0) & (before(ao) < 0), (m < 0) & (ao < 0) & (before(ao) > 0)
    if name == "hlhb":
        r, a, z, x = rsi((b.o + c) / 2, 10), ema(c, 5), ema(c, 10), adx(b)
        return over(r, 50) & over(a, z) & (x > 25), over(-r, -50) & over(z, a) & (x > 25)
    if name == "cluc":
        lo, m, _ = band(typical, 20, 2)
        return (c < ema(c, 50)) & (c < 0.985 * lo), c > m
    if name == "cofibit":
        k, d = fast(b)
        return (b.o < ema(b.l, 5)) & over(k, d) & (k < 25) & (d < 25) & (adx(b) > 25), (b.o >= ema(b.h, 5)) | over(k, 75) | over(d, 75)
    if name == "simple":
        (m, s), r, u = macd(c), rsi(c, 7), band(c, 12, 2)[2]
        return (m > 0) & (m > s) & (u > before(u)) & (r > 70), r > 80
    if name == "tdsequential":
        dn, up = run(c < before(c, 4)), run(c > before(c, 4))
        i = np.arange(len(c))

        def beyond(n: np.ndarray, x: np.ndarray) -> np.ndarray:
            """Did bar 8 or a later one go beyond bar 6 or 7 of the count?"""
            six, seven = x[np.maximum(i - n + 6, 0)], x[np.maximum(i - n + 7, 0)]
            now = (n >= 8) & ((x < six) | (x < seven))
            return now | ((n == 9) & np.r_[False, now[:-1]])
        return beyond(dn, b.l) & (dn > 8), beyond(up, -b.h) | (up > 8)
    if name == "strategy001":
        a, m, z, (o, x) = ema(c, 20), ema(c, 50), ema(c, 100), heikin(b)
        return over(a, m) & (x > a) & (o < x), over(m, z) & (x < a) & (o > x)
    if name == "sample":
        r, t, m = rsi(c, 14), tema(c, 9), band(typical, 20, 2)[1]
        return over(r, 30) & (t <= m) & (t > before(t)), over(r, 70) & (t > m) & (t < before(t))
    if name == "doublema":
        a, z = mean(c, 10), mean(c, 20)
        return over(a, z), over(z, a)
    if name == "turtle":
        return c > extreme(b.h, 20, np.max), c < extreme(b.l, 10, np.min)
    if name == "macdosc":
        a, z = mean(c, 10), mean(c, 21)
        return over(a, z), a < z
    if name == "sar":
        s = sar(b)
        return over(c, s), c < s
    if name == "ppo":
        z = ema(c, 26)
        p = 100 * (ema(c, 12) - z) / z
        x = p - ema(p, 9)
        return run(x > 0.025) >= 2, run(x < -0.025) >= 2
    if name == "rsi3070":
        r = rsi(c, 14)
        return r < 30, r > 70
    if name == "connors":
        return (c > mean(c, 200)) & (rsi2(c) <= 10), c > mean(c, 5)
    if name == "donchian":
        return (c > extreme(b.h, 20, np.max)) & (c > mean(c, 200)), c < extreme(b.l, 20, np.min)
    if name == "golden":
        a, z = mean(c, 50), mean(c, 200)
        return a > z, a < z
    raise KeyError(name)


def signals(name: str, b: Candles, size: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The same three answers as active.signals: buy, reason gone, distance of Wick's stop."""
    stop = atr(b) * (3 if size == "1d" else 4)
    with np.errstate(invalid="ignore"):
        buy, leave = rule(name, b)
    return buy & (np.arange(len(b)) >= 200) & (stop > 0), leave, stop

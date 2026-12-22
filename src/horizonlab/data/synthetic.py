"""Seeded synthetic market for the offline demo. It is invented data and says nothing about real performance.

Daily returns follow a slow regime switching drift with some persistence, so that trends, ranges and breakouts occur.
Intraday bars are Brownian bridges between consecutive daily values. Prices use realistic magnitudes and ticks.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import numpy as np
import pandas as pd

from ..calendars import get_calendar
from ..config import INSTRUMENTS
from ..market import CorporateAction, InstrumentData
from ..util import epoch

# start price, daily volatility, yearly growth of the anchor line, pull to the anchor in sessions, day to day persistence, decimals
PARAMS = {"SPY": (330.0, 0.009, 0.09, 250, 0.10, 2), "BTC/USDT": (21000.0, 0.024, 0.20, 220, 0.24, 2), "ETH/USDT": (900.0, 0.030, 0.20, 200, 0.24, 2),
          "SOL/USDT": (45.0, 0.036, 0.18, 180, 0.24, 2), "EUR_USD": (1.10, 0.0048, 0.0, 160, 0.10, 5), "USD_JPY": (128.0, 0.0056, 0.015, 160, 0.10, 3),
          "GBP_USD": (1.27, 0.0052, 0.0, 160, 0.10, 5)}
VERSION = "synthetic-1.1.0"


def generate(symbol: str, start: datetime, end: datetime, seed: int) -> InstrumentData:
    ins, (p0, vol, growth, pull, ar, dec) = INSTRUMENTS[symbol], PARAMS[symbol]
    cal = get_calendar(ins.calendar)
    rng = np.random.Generator(np.random.PCG64([seed, sum(map(ord, symbol))]))
    ss = [s for s in cal.sessions if s.open >= start and s.close <= end]
    n, per_year = len(ss), 365 if ins.market == "crypto" else 252
    state, st = np.empty(n), 1.0
    for i, u in enumerate(rng.random(n)):
        if u < 1 / 45:
            st = rng.choice([1.0, 0.0, -1.0], p=[0.45, 0.30, 0.25])
        state[i] = st
    sv = vol * np.where(state == 0.0, 0.7, 1.05)
    r, prev, gap = np.empty(n), 0.0, 0.0              # gap: log distance from the growing anchor line
    for i, z in enumerate(rng.standard_normal(n)):
        prev = ar * prev + sv[i] * z
        r[i] = prev + 0.14 * vol * state[i] - gap / pull + growth / per_year
        gap += r[i] - growth / per_year
    o_ts, last = [], np.log(p0)
    o, h, l, c = [], [], [], []
    for i, ses in enumerate(ss):
        k = int((ses.close - ses.open).total_seconds() // 1800)
        w = np.r_[0.0, np.cumsum(rng.standard_normal(k))] / np.sqrt(k)
        path = last + r[i] * np.arange(k + 1) / k + sv[i] * 0.85 * (w - w[-1] * np.arange(k + 1) / k)
        wick = np.abs(rng.standard_normal((2, k))) * sv[i] / np.sqrt(k) * 0.5
        a, b = path[:-1], path[1:]
        o.append(np.exp(a)), c.append(np.exp(b))
        h.append(np.exp(np.maximum(a, b) + wick[0])), l.append(np.exp(np.minimum(a, b) - wick[1]))
        o_ts.append(epoch(ses.open) + 1800 * np.arange(k))
        last = path[-1]
    ts = np.concatenate(o_ts).astype(np.int64)
    df = pd.DataFrame({"open_ts": ts, "close_ts": ts + 1800, "open": np.round(np.concatenate(o), dec), "high": np.round(np.concatenate(h), dec),
                       "low": np.round(np.concatenate(l), dec), "close": np.round(np.concatenate(c), dec), "volume": 0.0})
    df["high"], df["low"] = df[["open", "high", "close"]].max(axis=1), df[["open", "low", "close"]].min(axis=1)
    acts: tuple[CorporateAction, ...] = ()
    if ins.market == "equity":
        out, d = [], None
        firsts = [s for s in ss if cal.is_first_of_month(s) and s.label.month in (3, 6, 9, 12)]
        for f in firsts:
            d = cal.offset(f, 13)
            if d.close <= end:
                pay = cal.offset(d, 25)
                out.append(CorporateAction("dividend", d.label.isoformat(), Decimal("1.60"), pay.label.isoformat(), "synthetic quarterly dividend"))
        acts = tuple(out)
    return InstrumentData(symbol, df, acts, source=f"synthetic market generator {VERSION}, seed {seed}", synthetic=True)

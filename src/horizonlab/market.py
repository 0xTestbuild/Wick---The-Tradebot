"""Market observations and causal indicators.

InstrumentData stores 30 minute bars and derives daily and monthly bars. Every derived value at index i uses only
bars that completed at or before i. Signals use a forward adjusted series (splits and dividends enter when they
happen, so earlier values never change). Fills, stops and marks always use raw prices.
"""
from __future__ import annotations

import hashlib
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from functools import cached_property

import numpy as np
import pandas as pd

from .calendars import VenueCalendar, get_calendar
from .config import INSTRUMENTS, Category, StrategyParams
from .models import Quote, VenueRules
from .util import D, epoch, from_epoch


@dataclass(frozen=True)
class CorporateAction:
    kind: str                  # 'dividend', 'split', 'delist'
    ex_date: str               # venue session label, ISO date
    amount: Decimal            # dividend per share, split ratio (new per old) or final cash per share
    pay_date: str | None = None
    source: str = "fixture"


def ema(x: np.ndarray, n: int) -> np.ndarray:
    return pd.Series(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def wilder(x: np.ndarray, n: int) -> np.ndarray:
    return pd.Series(x).ewm(alpha=1 / n, adjust=False, min_periods=n).mean().to_numpy()


def true_range(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    pc = np.r_[np.nan, c[:-1]]
    tr = np.fmax(h - l, np.fmax(np.abs(h - pc), np.abs(l - pc)))
    return tr


def adx(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> np.ndarray:
    up, dn = np.diff(h, prepend=np.nan), -np.diff(l, prepend=np.nan)
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr = wilder(true_range(h, l, c), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi, ndi = 100 * wilder(pdm, n) / atr, 100 * wilder(ndm, n) / atr
        dx = 100 * np.abs(pdi - ndi) / (pdi + ndi)
    return wilder(np.nan_to_num(dx, nan=0.0), n)


def rsi(c: np.ndarray, n: int) -> np.ndarray:
    d = np.diff(c, prepend=np.nan)
    up, dn = wilder(np.where(d > 0, d, 0.0), n), wilder(np.where(d < 0, -d, 0.0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(dn == 0, np.where(up == 0, 50.0, 100.0), 100 - 100 / (1 + up / dn))


@dataclass
class Indicators:
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    ema_f: np.ndarray
    ema_s: np.ndarray
    adx: np.ndarray
    rsi: np.ndarray
    bb_mid: np.ndarray
    bb_up: np.ndarray
    bb_lo: np.ndarray
    don_hi: np.ndarray
    don_lo: np.ndarray
    don_xhi: np.ndarray
    don_xlo: np.ndarray
    atr: np.ndarray
    vol_ratio: np.ndarray
    warmup: int


def indicators(h: np.ndarray, l: np.ndarray, c: np.ndarray, p: StrategyParams) -> Indicators:
    s, sh, sl = pd.Series(c), pd.Series(h), pd.Series(l)
    mid, sd = s.rolling(p.bb_n).mean(), s.rolling(p.bb_n).std(ddof=0)
    tr = true_range(h, l, c)
    atr = wilder(tr, p.atr_n)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = atr / wilder(tr, p.atr_slow)
    return Indicators(
        h, l, c, ema(c, p.ema_fast), ema(c, p.ema_slow), adx(h, l, c, p.adx_n), rsi(c, p.rsi_n),
        mid.to_numpy(), (mid + p.bb_k * sd).to_numpy(), (mid - p.bb_k * sd).to_numpy(),
        # Donchian channels use prior bars only: the current bar is excluded by shift(1)
        sh.rolling(p.donchian_entry).max().shift(1).to_numpy(), sl.rolling(p.donchian_entry).min().shift(1).to_numpy(),
        sh.rolling(p.donchian_exit).max().shift(1).to_numpy(), sl.rolling(p.donchian_exit).min().shift(1).to_numpy(),
        atr, ratio, warmup=max(p.atr_slow, p.ema_slow, p.donchian_entry, 2 * p.adx_n) + 1)


class InstrumentData:
    COLS = ["open_ts", "close_ts", "open", "high", "low", "close", "volume"]

    def __init__(self, symbol: str, df: pd.DataFrame, actions: tuple[CorporateAction, ...] = (), *,
                 source: str = "synthetic", synthetic: bool = True, access: str = "generated locally"):
        self.symbol, self.instrument = symbol, INSTRUMENTS[symbol]
        self.cal: VenueCalendar = get_calendar(self.instrument.calendar)
        df = df.sort_values("close_ts", kind="stable")
        self.duplicates = int(df["close_ts"].duplicated().sum())
        df = df.drop_duplicates("close_ts", keep="first")       # a later duplicate never rewrites the first record
        self.op = df["open_ts"].to_numpy(np.int64)
        self.cl = df["close_ts"].to_numpy(np.int64)
        self.o, self.h, self.l, self.c = (df[k].to_numpy(np.float64) for k in ("open", "high", "low", "close"))
        self.v = df["volume"].to_numpy(np.float64) if "volume" in df else np.zeros(len(df))
        self.bid_close = df["bid_close"].to_numpy(np.float64) if "bid_close" in df else None
        self.ask_close = df["ask_close"].to_numpy(np.float64) if "ask_close" in df else None
        self.bid_open = df["bid_open"].to_numpy(np.float64) if "bid_open" in df else None
        self.ask_open = df["ask_open"].to_numpy(np.float64) if "ask_open" in df else None
        self.actions = tuple(sorted(actions, key=lambda a: a.ex_date))
        self.source, self.synthetic, self.access = source, synthetic, access
        self.pos_open = {int(t): i for i, t in enumerate(self.op)}
        self.pos_close = {int(t): i for i, t in enumerate(self.cl)}
        self._ind: dict[tuple, Indicators] = {}

    def __len__(self) -> int:
        return len(self.cl)

    @cached_property
    def fingerprint(self) -> str:
        h = hashlib.sha256(self.symbol.encode())
        for a in (self.op, self.cl, self.o, self.h, self.l, self.c):
            h.update(a.tobytes())
        h.update(repr(self.actions).encode())
        return h.hexdigest()

    @cached_property
    def _month_hash(self) -> dict[int, str]:
        """Chained digests per calendar month, so a data vintage covers only bars up to its own cutoff."""
        out, h, m = {}, hashlib.sha256(self.symbol.encode()), (self.cl // 86400).astype("datetime64[D]").astype("datetime64[M]").astype(int)
        cuts = np.flatnonzero(np.diff(m)) + 1
        for a, b in zip(np.r_[0, cuts], np.r_[cuts, len(m)]):
            out[int(a)] = h.hexdigest()
            for arr in (self.cl, self.o, self.h, self.l, self.c):
                h.update(arr[a:b].tobytes())
        return out

    @cached_property
    def _month_starts(self) -> list[int]:
        return sorted(self._month_hash)

    def vintage(self, idx: int) -> str:
        a = self._month_starts[bisect_right(self._month_starts, idx) - 1]
        h = hashlib.sha256(self._month_hash[a].encode())
        for arr in (self.cl, self.o, self.h, self.l, self.c):
            h.update(arr[a:idx + 1].tobytes())
        return h.hexdigest()[:16]

    # --- adjustment ---
    @cached_property
    def _factors(self) -> tuple[np.ndarray, np.ndarray]:
        """(signal factor, split only factor) per bar, both cumulative forward from the first bar."""
        sig, spl = np.ones(len(self.cl)), np.ones(len(self.cl))
        for a in self.actions:
            s = self.cal.session_for_label(pd.Timestamp(a.ex_date).date())
            if s is None:
                continue
            i = int(np.searchsorted(self.op, epoch(s.open)))
            if i == 0 or i >= len(self.op):
                continue
            if a.kind == "split":
                sig[i:] *= float(a.amount)
                spl[i:] *= float(a.amount)
            elif a.kind == "dividend":
                prev = self.c[i - 1]
                sig[i:] *= prev / (prev - float(a.amount))
        return sig, spl

    @property
    def sig_factor(self) -> np.ndarray:
        return self._factors[0]

    @property
    def split_factor(self) -> np.ndarray:
        return self._factors[1]

    # --- sessions ---
    @cached_property
    def s_lo(self) -> int:
        return self.cal.last_session_opened(from_epoch(int(self.op[0]))).index

    @cached_property
    def s_hi(self) -> int:
        """Last session with any data."""
        return self.cal.last_session_opened(from_epoch(int(self.op[-1]))).index

    @cached_property
    def review_epochs(self) -> np.ndarray:
        """Review time for every calendar session from s_lo to the end of the calendar."""
        return np.array([epoch(r) for r in self.cal._reviews[self.s_lo:]], dtype=np.int64)

    @cached_property
    def review_idx(self) -> np.ndarray:
        """Last bar completed at or before each review inside [s_lo, s_hi]."""
        n = self.s_hi - self.s_lo + 1
        return np.searchsorted(self.cl, self.review_epochs[:n], side="right") - 1

    @cached_property
    def daily(self) -> dict[str, np.ndarray]:
        """Completed daily bars. sess is the calendar session index; a bar is usable after that session closes."""
        opens = np.array([epoch(t) for t in self.cal._opens[self.s_lo:self.s_hi + 2]], dtype=np.int64)
        sess = np.searchsorted(opens, self.op, side="right") - 1 + self.s_lo
        f = self.sig_factor
        g = pd.DataFrame({"s": sess, "h": self.h * f, "l": self.l * f, "c": self.c * f, "cl": self.cl}).groupby("s")
        d = g.agg(h=("h", "max"), l=("l", "min"), c=("c", "last"), n=("c", "size"), cl=("cl", "last"))
        return {"sess": d.index.to_numpy(np.int64), **{k: d[k].to_numpy() for k in ("h", "l", "c", "n", "cl")}}

    @cached_property
    def monthly(self) -> dict[str, np.ndarray]:
        lab = [self.cal.sessions[i].label for i in self.daily["sess"]]
        key = np.array([d.year * 12 + d.month for d in lab])
        last = np.r_[np.flatnonzero(np.diff(key)), len(key) - 1]
        return {"key": key[last], "c": self.daily["c"][last]}

    def n_daily_before(self, session_index: int) -> int:
        return int(np.searchsorted(self.daily["sess"], session_index))

    def ind(self, category: Category, p: StrategyParams) -> Indicators:
        tf = "bar" if category == Category.SHORT else "day"
        k = (tf, p)
        if k not in self._ind:
            if tf == "bar":
                f = self.sig_factor
                self._ind[k] = indicators(self.h * f, self.l * f, self.c * f, p)
            else:
                d = self.daily
                self._ind[k] = indicators(d["h"], d["l"], d["c"], p)
        return self._ind[k]

    # --- quotes ---
    def quote_at_close(self, i: int, rules: VenueRules) -> Quote:
        return self._quote(self.c[i], int(self.cl[i]), rules, self.bid_close, self.ask_close, i)

    def quote_at_open(self, i: int, rules: VenueRules) -> Quote:
        return self._quote(self.o[i], int(self.op[i]), rules, self.bid_open, self.ask_open, i)

    def _quote(self, px: float, ts: int, rules: VenueRules, bid, ask, i: int) -> Quote:
        if bid is not None and ask is not None:
            b, a = D(float(bid[i])), D(float(ask[i]))
            return Quote(self.symbol, from_epoch(ts), b, a, D(float(px)), self.source, simulated_spread=False)
        mid = D(float(px))
        hs = mid * rules.half_spread_bps / 10000
        return Quote(self.symbol, from_epoch(ts), mid - hs, mid + hs, mid, self.source)

    def slice_until(self, ts: datetime) -> "InstrumentData":
        """Only bars completed by ts. Used by the paper feed and the leakage tests."""
        k = int(np.searchsorted(self.cl, epoch(ts), side="right"))
        return InstrumentData(self.symbol, self.frame().iloc[:k], self.actions, source=self.source,
                              synthetic=self.synthetic, access=self.access)

    def frame(self) -> pd.DataFrame:
        d = {"open_ts": self.op, "close_ts": self.cl, "open": self.o, "high": self.h, "low": self.l, "close": self.c,
             "volume": self.v}
        for k in ("bid_close", "ask_close", "bid_open", "ask_open"):
            if getattr(self, k) is not None:
                d[k] = getattr(self, k)
        return pd.DataFrame(d)


def nth_bar_close(cal: VenueCalendar, ts: datetime, n: int) -> datetime:
    """Close of the n-th eligible 30 minute bar that starts at or after ts."""
    bar = timedelta(minutes=30)
    s = cal.session_at(ts) or cal.sessions[bisect_right(cal._opens, ts)]
    t = max(ts, s.open)
    while True:
        k = int((s.close - t) / bar)
        if n <= k:
            return t + n * bar
        n -= k
        s = cal.sessions[s.index + 1]
        t = s.open

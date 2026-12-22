"""Rules based signals and regimes. Formulas, warmup and exits are documented in docs/STRATEGIES.md.

A strategy that opened a trade manages that trade's thesis until it closes, even if the router later prefers
another strategy. Signals never look at money, positions or forecasts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import numpy as np

from .config import Category, StrategyParams
from .market import InstrumentData

STRATEGY_VERSION = "strat-1.0.0"


class Regime(StrEnum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    HIGH_VOL_BREAKOUT = "HIGH_VOL_BREAKOUT"
    BULL_TREND = "BULL_TREND"
    BEAR_TREND = "BEAR_TREND"
    LOW_VOL_RANGE = "LOW_VOL_RANGE"
    ABSTAIN = "ABSTAIN"


# Evaluated top to bottom, first match wins.
PRECEDENCE = list(Regime)
ROUTE = {Regime.HIGH_VOL_BREAKOUT: "donchian_breakout", Regime.BULL_TREND: "ema_adx", Regime.BEAR_TREND: "ema_adx",
         Regime.LOW_VOL_RANGE: "rsi_bb_reversion"}
STRATEGIES = ("ema_adx", "rsi_bb_reversion", "donchian_breakout", "monthly_trend", "annual_rebalance")


@dataclass
class Ctx:
    data: InstrumentData
    category: Category
    params: StrategyParams
    bar: int                 # last completed 30 minute bar
    session: int             # calendar session index of the decision
    allow_short: bool

    @property
    def i(self) -> int:
        """Index into the timeframe used by this category."""
        return self.bar if self.category == Category.SHORT else self.data.n_daily_before(self.session) - 1

    @property
    def month_key(self) -> int:
        d = self.data.cal.sessions[self.session].label
        return d.year * 12 + d.month


@dataclass
class Signal:
    strategy: str
    direction: int            # +1, -1 or 0
    reason_code: str
    thesis: str = ""
    invalidation: str = ""
    stop_distance: float = 0.0      # raw price units
    take_profit: float | None = None
    inputs: dict[str, Any] = field(default_factory=dict)


def _f(x: float) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), 8)


def regime(ctx: Ctx) -> tuple[Regime, dict[str, Any]]:
    if ctx.category == Category.LONG:
        m = _month_state(ctx)
        if m is None:
            return Regime.INSUFFICIENT_DATA, {}
        close, sma = m
        return (Regime.BULL_TREND if close > sma else Regime.BEAR_TREND), {"month_close": _f(close), "month_sma": _f(sma)}
    ind, i, p = ctx.data.ind(ctx.category, ctx.params), ctx.i, ctx.params
    if i < ind.warmup or i < 0:
        return Regime.INSUFFICIENT_DATA, {"bars": i + 1, "needed": ind.warmup + 1}
    c, x = ind.c[i], {"close": _f(ind.c[i]), "ema_fast": _f(ind.ema_f[i]), "ema_slow": _f(ind.ema_s[i]),
                      "adx": _f(ind.adx[i]), "rsi": _f(ind.rsi[i]), "bb_low": _f(ind.bb_lo[i]), "bb_high": _f(ind.bb_up[i]),
                      "donchian_high": _f(ind.don_hi[i]), "donchian_low": _f(ind.don_lo[i]), "atr": _f(ind.atr[i]),
                      "vol_ratio": _f(ind.vol_ratio[i])}
    if ind.vol_ratio[i] >= p.breakout_vol_ratio and (c > ind.don_hi[i] or c < ind.don_lo[i]):
        return Regime.HIGH_VOL_BREAKOUT, x
    if ind.adx[i] >= p.adx_min:
        return (Regime.BULL_TREND if ind.ema_f[i] > ind.ema_s[i] else Regime.BEAR_TREND), x
    if ind.vol_ratio[i] < p.range_vol_ratio:
        return Regime.LOW_VOL_RANGE, x
    return Regime.ABSTAIN, x


def _month_state(ctx: Ctx) -> tuple[float, float] | None:
    m, n = ctx.data.monthly, ctx.params.month_sma
    k = int(np.searchsorted(m["key"], ctx.month_key))       # months strictly before the current one are complete
    if k < n or m["key"][k - 1] != ctx.month_key - 1:
        return None
    return float(m["c"][k - 1]), float(m["c"][k - n:k].mean())


def _raw(ctx: Ctx, adjusted: float) -> float:
    """Convert a distance or level from the signal scale to raw price at the decision bar."""
    return adjusted / float(ctx.data.sig_factor[ctx.bar])


def _long_atr(ctx: Ctx) -> float:
    """20 day average true range of completed daily bars, signal scale."""
    from .market import true_range
    j, n, d = ctx.data.n_daily_before(ctx.session), ctx.params.atr_long_n, ctx.data.daily
    a = max(0, j - n - 1)
    tr = true_range(d["h"][a:j], d["l"][a:j], d["c"][a:j])
    return float(np.nanmean(tr[-n:])) if len(tr) >= n else float("nan")


UNIT = {Category.SHORT: "30 minute", Category.MID: "daily", Category.LONG: "monthly"}


def entry_signal(name: str, ctx: Ctx, stop_mult: float) -> Signal:
    """Positive entry condition of a strategy, or direction 0 with a reason."""
    p = ctx.params
    if name in ("monthly_trend", "annual_rebalance"):
        m, atr = _month_state(ctx), _long_atr(ctx)
        if (m is None and name == "monthly_trend") or not np.isfinite(atr):
            return Signal(name, 0, "INSUFFICIENT_DATA")
        inputs = {"month_close": _f(m[0]) if m else None, "month_sma": _f(m[1]) if m else None, "atr20": _f(atr)}
        dist = _raw(ctx, atr * stop_mult)
        if name == "annual_rebalance":
            return Signal(name, 1, "ANNUAL_REBALANCE", "Hold the asset for the published annual rebalance period.",
                          "Protective stop only.", dist, None, inputs)
        close, sma = m
        if close > sma:
            return Signal(name, 1, "MONTH_CLOSE_ABOVE_SMA",
                          f"The last completed monthly close is above its {p.month_sma} month average.",
                          f"A completed monthly close below the {p.month_sma} month average.", dist, None, inputs)
        if ctx.allow_short:
            return Signal(name, -1, "MONTH_CLOSE_BELOW_SMA",
                          f"The last completed monthly close is below its {p.month_sma} month average.",
                          f"A completed monthly close above the {p.month_sma} month average.", dist, None, inputs)
        return Signal(name, 0, "TREND_DOWN_LONG_ONLY", inputs=inputs)
    ind, i = ctx.data.ind(ctx.category, p), ctx.i
    if i < ind.warmup:
        return Signal(name, 0, "INSUFFICIENT_DATA")
    c, atr, unit = ind.c[i], ind.atr[i], UNIT[ctx.category]
    dist = _raw(ctx, atr * stop_mult)
    inputs = {"close": _f(c), "atr": _f(atr), "adx": _f(ind.adx[i]), "ema_fast": _f(ind.ema_f[i]),
              "ema_slow": _f(ind.ema_s[i]), "rsi": _f(ind.rsi[i])}
    if name == "ema_adx":
        if ind.adx[i] < p.adx_min:
            return Signal(name, 0, "NO_TREND", inputs=inputs)
        up = ind.ema_f[i] > ind.ema_s[i] and c > ind.ema_f[i]
        dn = ind.ema_f[i] < ind.ema_s[i] and c < ind.ema_f[i]
        if up:
            return Signal(name, 1, "EMA_TREND_UP", f"The fast average is above the slow average on {unit} bars and trend "
                          f"strength (ADX) is {ind.adx[i]:.0f}.", "The fast average falls below the slow average.", dist, None, inputs)
        if dn and ctx.allow_short:
            return Signal(name, -1, "EMA_TREND_DOWN", f"The fast average is below the slow average on {unit} bars and trend "
                          f"strength (ADX) is {ind.adx[i]:.0f}.", "The fast average rises above the slow average.", dist, None, inputs)
        return Signal(name, 0, "TREND_DOWN_LONG_ONLY" if dn else "PRICE_AGAINST_TREND", inputs=inputs)
    if name == "rsi_bb_reversion":
        inputs |= {"bb_low": _f(ind.bb_lo[i]), "bb_mid": _f(ind.bb_mid[i]), "bb_high": _f(ind.bb_up[i])}
        tp = _raw(ctx, ind.bb_mid[i])
        if ind.rsi[i] <= p.rsi_low and c < ind.bb_lo[i]:
            return Signal(name, 1, "OVERSOLD", f"Price is below its lower Bollinger Band with RSI {ind.rsi[i]:.0f} on {unit} "
                          "bars; the rule expects a move back to the average.", "The protective stop, or price already back at the average.",
                          dist, tp, inputs)
        if ind.rsi[i] >= p.rsi_high and c > ind.bb_up[i] and ctx.allow_short:
            return Signal(name, -1, "OVERBOUGHT", f"Price is above its upper Bollinger Band with RSI {ind.rsi[i]:.0f} on {unit} "
                          "bars; the rule expects a move back to the average.", "The protective stop, or price already back at the average.",
                          dist, tp, inputs)
        return Signal(name, 0, "NOT_STRETCHED", inputs=inputs)
    if name == "donchian_breakout":
        inputs |= {"channel_high": _f(ind.don_hi[i]), "channel_low": _f(ind.don_lo[i])}
        if c > ind.don_hi[i]:
            return Signal(name, 1, "BREAKOUT_UP", f"Price closed above the highest high of the previous {p.donchian_entry} {unit} bars.",
                          f"A close below the lowest low of the previous {p.donchian_exit} bars.", dist, None, inputs)
        if c < ind.don_lo[i] and ctx.allow_short:
            return Signal(name, -1, "BREAKOUT_DOWN", f"Price closed below the lowest low of the previous {p.donchian_entry} {unit} bars.",
                          f"A close above the highest high of the previous {p.donchian_exit} bars.", dist, None, inputs)
        return Signal(name, 0, "NO_BREAKOUT", inputs=inputs)
    raise KeyError(name)


def thesis_broken(name: str, ctx: Ctx, direction: int) -> tuple[bool, str, dict[str, Any]]:
    """Is the invalidation rule of the strategy that opened the trade met on completed bars?"""
    if name == "annual_rebalance":
        return False, "", {}
    if name == "monthly_trend":
        m = _month_state(ctx)
        if m is None:
            return False, "", {}
        bad = m[0] < m[1] if direction > 0 else m[0] > m[1]
        return bad, "The completed monthly close crossed its average against the position." if bad else "", {
            "month_close": _f(m[0]), "month_sma": _f(m[1])}
    ind, i = ctx.data.ind(ctx.category, ctx.params), ctx.i
    if i < ind.warmup:
        return False, "", {}
    c = ind.c[i]
    if name == "ema_adx":
        bad = (ind.ema_f[i] < ind.ema_s[i]) if direction > 0 else (ind.ema_f[i] > ind.ema_s[i])
        return bad, "The fast average crossed the slow average against the position." if bad else "", {
            "ema_fast": _f(ind.ema_f[i]), "ema_slow": _f(ind.ema_s[i])}
    if name == "donchian_breakout":
        bad = c < ind.don_xlo[i] if direction > 0 else c > ind.don_xhi[i]
        return bad, "Price closed through the exit channel." if bad else "", {
            "close": _f(c), "exit_low": _f(ind.don_xlo[i]), "exit_high": _f(ind.don_xhi[i])}
    if name == "rsi_bb_reversion":
        done = c >= ind.bb_mid[i] if direction > 0 else c <= ind.bb_mid[i]
        return done, "Price returned to its average, so the reversion trade is complete." if done else "", {
            "close": _f(c), "bb_mid": _f(ind.bb_mid[i])}
    return False, "", {}

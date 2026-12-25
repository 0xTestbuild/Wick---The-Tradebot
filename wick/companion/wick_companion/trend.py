"""The trend rules for coins, long and short, on candles of four hours.

The idea comes from the README of github.com/sohailk007/crypto-bot, which shows no licence. Nothing was copied: this is written from the
description. The test and its results: wick/research/PLAN_CRYPTOBOT.md and wick/docs/CRYPTOBOT.md.

A trade opens at the first price after the candle that gave the signal. Its stop stays three average ranges behind the best close since then.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .active import Candles, atr, extreme, mean

NAME = "trend55"
BREAK, AVERAGE, AWAY = 55, 50, 3.0      # candles of the breakout, days of the average, average ranges between price and stop
RISK, DAILY = 0.005, 0.03               # part of the account at risk in a trade, and the loss of a day after which no new trade opens (1% at the author, no better in our test)
SPAN = 4 * 3600


@dataclass
class Signals:
    side: np.ndarray            # 1 buys, -1 sells short, 0 does nothing
    close: np.ndarray
    dist: np.ndarray            # between the best close and the stop
    end: np.ndarray             # when the candle was finished


def daily(day: Candles, end: np.ndarray, n: int = AVERAGE) -> np.ndarray:
    """1 where the last day that was finished by then closed above its average, -1 below, 0 where there is no average yet."""
    if not len(day):
        return np.zeros(len(end))
    done = np.r_[day.t[1:], day.t[-1] + 86400]          # a day is finished when the next one begins
    way = np.nan_to_num(np.sign(day.c - mean(day.c, n)))
    k = np.searchsorted(done, end, side="right") - 1
    return np.where(k >= 0, way[np.maximum(k, 0)], 0)


def signals(b: Candles, day: Candles, short: bool = True, span: int = SPAN) -> Signals:
    """Every value at candle i uses prices up to its end and nothing later."""
    end = b.t // span * span + span
    way = daily(day, end)
    dist = AWAY * atr(b)
    up, down = (b.c > extreme(b.h, BREAK, np.max)) & (way > 0), (b.c < extreme(b.l, BREAK, np.min)) & (way < 0)
    return Signals(np.where(dist > 0, up.astype(int) - (down & short), 0), b.c, dist, end)


def reading(b: Candles, day: Candles, short: bool) -> str:
    """Where the rules stand on the last finished candle."""
    if len(b) <= BREAK or len(day) <= AVERAGE:
        return "Not enough history yet"
    p, way = float(b.c[-1]), daily(day, b.t[-1:] // SPAN * SPAN + SPAN)[0]
    if way > 0:
        return f"The last day closed above its 50 day average, so it may buy. The price is {1 - p / b.h[-BREAK - 1:-1].max():.1%} below its high of 55 candles and must close above it."
    if not short:
        return "The last day closed below its 50 day average. It buys no coin until that changes."
    return f"The last day closed below its 50 day average, so it may only sell short. The price is {p / b.l[-BREAK - 1:-1].min() - 1:.1%} above its low of 55 candles and must close below it."

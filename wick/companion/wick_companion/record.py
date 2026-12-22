"""What a bot's rule did in the past on one market, after costs: the only basis for "how sure" the bot is.

It walks through the same prices that the app downloaded. Each trade opens and closes at the closing price of the bar after its signal. It is a count of the past, not a forecast, and it says nothing about sizes or the loss limits.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import rules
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


def past(bot: Bot, b: rules.Bars, cost: float) -> Record:
    if len(b.c) < 260:
        return Record()
    sig = {k: rules.signals(bot, k, b) for k in bot.rules}
    out, entry, stop, own = [], None, 0.0, bot.rule
    for i in range(1, len(b.c)):
        k = i - 1
        if entry is None:
            own = next((n for n, x in sig.items() if x[0][k]), "")
            if own:
                entry, stop = b.c[i], b.c[i] - sig[own][2][k]
        elif b.c[k] <= stop or sig[own][1][k]:
            out.append(b.c[i] / entry - 1 - cost)
            entry = None
    if not out:
        return Record(since=b.day[0])
    r = np.array(out)
    clear = len(r) >= ENOUGH and r.mean() > 1.28 * r.std(ddof=1) / np.sqrt(len(r))         # the gain is larger than what luck often gives (one in ten)
    return Record(len(r), int((r > 0).sum()), float(r.mean()), b.day[0], "Medium" if clear else "Low")

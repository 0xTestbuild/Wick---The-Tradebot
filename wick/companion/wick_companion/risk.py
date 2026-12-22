"""Risk levels and the hard limits behind them. A level can only be tighter than the limits, never looser."""
from __future__ import annotations

from dataclasses import dataclass, fields
from decimal import Decimal

D = Decimal


@dataclass(frozen=True)
class Level:
    name: str
    text: str
    risk: Decimal                   # part of the account lost when the protective stop is hit
    position: Decimal               # largest single position, part of the account
    daily: Decimal                  # loss since midnight UTC that stops new trades for 24 hours
    fall: Decimal                   # fall from the highest value that stops new trades until the owner continues


HARD = Level("Hard limit", "", D("0.02"), D("1"), D("0.05"), D("0.15"))
LEVELS = {
    "safe": Level("Safe", "Small positions. New trades stop early on a bad day. Losses are still possible.", D("0.005"), D("0.25"), D("0.02"), D("0.06")),
    "balanced": Level("Balanced", "Medium positions and medium limits.", D("0.01"), D("0.50"), D("0.03"), D("0.10")),
    "aggressive": Level("Aggressive", "Bigger positions. Losses can be larger and come faster. It is not a way to earn more for sure.", D("0.02"), D("1"), D("0.05"), D("0.15")),
}
DEFAULT = "balanced"


def level(key: str) -> Level:
    """The chosen level, cut to the hard limits whatever the table says."""
    x = LEVELS.get(key, LEVELS[DEFAULT])
    return Level(x.name, x.text, *(min(getattr(x, f.name), getattr(HARD, f.name)) for f in fields(Level)[2:]))


def size(lv: Level, equity: Decimal, cash: Decimal, price: Decimal, stop: Decimal, fee_rate: Decimal, step: Decimal) -> Decimal:
    """The smallest of: loss at the stop, largest position, and free cash with the fee kept back. Nothing is ever borrowed."""
    if price <= 0 or stop <= 0 or equity <= 0:
        return D(0)
    q = min(lv.risk * equity / stop, lv.position * equity / price, cash / (price * (1 + 2 * fee_rate)))
    return max(D(0), (q // step) * step)

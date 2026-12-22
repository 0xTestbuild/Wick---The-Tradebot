"""Live account: switched off in this release. What exists is the full set of safeguards, and a rehearsal on a simulated broker.

RELEASED is False and no broker connection for live orders exists. Turning live trading on is a reviewed code change, never a setting.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from .desk import CENT, D, LiveRefused, Offer, Refused, usd
from .practice import PracticeDesk
from .simulator import SimBroker

RELEASED = False
PHRASE = "I CAN LOSE THIS MONEY"
AUTO_PHRASE = "TRADE WITHOUT ASKING ME"
HOURS = 24
MAX_ORDER, MAX_DAY, MAX_TOTAL = D(500), D(1000), D(2000)          # nobody can set more than this, whatever they type


@dataclass(frozen=True)
class Limits:
    order: Decimal                  # one new trade
    day: Decimal                    # all new trades of one day
    total: Decimal                  # everything held at once
    loss: Decimal                   # realized loss of one day that ends new trades

    @classmethod
    def read(cls, m: dict[str, Any]) -> "Limits":
        try:
            x = cls(*(D(str(m[k])).quantize(CENT) for k in ("order", "day", "total", "loss")))
        except (KeyError, InvalidOperation, ValueError):
            raise ValueError("Fill in all four limits as amounts in dollars") from None
        if not all(v.is_finite() and v > 0 for v in (x.order, x.day, x.total, x.loss)):
            raise ValueError("Every limit must be more than $0")
        if x.order > MAX_ORDER or x.day > MAX_DAY or x.total > MAX_TOTAL:
            raise ValueError(f"The highest possible limits are {usd(MAX_ORDER)} per trade, {usd(MAX_DAY)} per day and {usd(MAX_TOTAL)} in total")
        if not x.order <= x.day <= x.total or x.loss > x.total:
            raise ValueError("One trade can't be above the day's limit, the day's limit can't be above the total, and the loss can't be above the total")
        return x


@dataclass(frozen=True)
class Activation:
    limits: Limits
    until: datetime

    @classmethod
    def make(cls, limits: Limits, phrase: str, now: datetime) -> "Activation":
        if phrase.strip() != PHRASE:
            raise ValueError(f"Type exactly: {PHRASE}")
        return cls(limits, now + timedelta(hours=HOURS))


def allow(broker: Any) -> None:
    """The lock. Only the simulated broker passes while live trading is not released."""
    if not RELEASED and type(broker) is not SimBroker:
        raise LiveRefused("Live trading is switched off in this release")


class Rehearsal(PracticeDesk):
    """The live path with every limit, on the simulated broker."""
    name = "Live rehearsal"
    note = "Simulated broker. No real order can leave."

    def __init__(self, home, bot, feeds, activation: Activation, **kw: Any):
        super().__init__(home, bot, feeds, budget=activation.limits.total, **kw)
        allow(self.broker)
        self.activation = activation

    def spent_today(self) -> Decimal:
        day = self.today()
        rows = self.db.execute("SELECT i.qty, i.price, i.filled, i.state FROM intents i JOIN reasons r ON r.intent=i.intent WHERE i.opens=1 AND substr(r.at,1,10)=?", (day,))
        return sum((D(q if s in ("PENDING", "PARTIAL", "UNKNOWN", "FILLED") else f) * D(p) for q, p, f, s in rows), D(0))

    def lost_today(self) -> Decimal:
        return -sum((min(D(x["net"]), D(0)) for x in self.finished() if x["at"][:10] == self.today()), D(0))

    def limit(self, value: Decimal) -> str:
        lim, held = self.activation.limits, sum((self.lot(s).cost for s in self.held()), D(0))
        if self.feeds.now() >= self.activation.until:
            return "Activation has expired"
        if self.lost_today() >= lim.loss:
            return "Daily loss limit reached"
        if value > lim.order:
            return "Above your limit per trade"
        if self.spent_today() + value > lim.day:
            return "Above your limit per day"
        return "Above your total limit" if held + value > lim.total else ""

    def amount(self, symbol: str, stop: float | None = None) -> Decimal:
        """Never offer more than one trade may cost."""
        from .bots import kind
        from .practice import STEP
        q, p = super().amount(symbol, stop), self.side_price(symbol, "BUY")
        if not q:
            return q
        step = STEP[kind(symbol)]
        return min(q, (self.activation.limits.order * D("0.99") / p) // step * step)

    def check(self, o: Offer) -> None:
        super().check(o)
        if o.opens and (w := self.limit(o.total)):
            raise Refused(w)

    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        allow(self.broker)
        super().submit(intent, o, protective=protective)

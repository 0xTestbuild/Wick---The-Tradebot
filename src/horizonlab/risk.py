"""Loss halts per allocation and for the whole portfolio.

Daily loss: marked equity at or below 95% of its value at 00:00 UTC, adjusted for external flows, halts entries for
24 hours from the first crossing. Drawdown: a 15% decline from the persisted, flow adjusted high water mark halts
entries until an audited manual reset. Neither a restart nor an extension clears a halt.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from .config import RiskConfig
from .util import D, ds, iso, parse_iso


@dataclass
class RiskScope:
    scope: str
    day: str
    day_start: Decimal
    hwm: Decimal
    halt_until: datetime | None = None
    dd_since: datetime | None = None

    def doc(self) -> dict[str, Any]:
        d = asdict(self)
        return {k: (ds(v) if isinstance(v, Decimal) else iso(v) if isinstance(v, datetime) else v) for k, v in d.items()}

    @classmethod
    def load(cls, d: dict[str, Any]) -> RiskScope:
        p = lambda v: parse_iso(v) if v else None    # noqa: E731
        return cls(d["scope"], d["day"], D(d["day_start"]), D(d["hwm"]), p(d["halt_until"]), p(d["dd_since"]))

    def halted(self, now: datetime) -> str | None:
        if self.dd_since is not None:
            return "DRAWDOWN_HALT"
        if self.halt_until is not None and now < self.halt_until:
            return "DAILY_LOSS_HALT"
        return None

    def roll_day(self, now: datetime, equity: Decimal) -> bool:
        day = now.date().isoformat()
        if day == self.day:
            return False
        self.day, self.day_start = day, equity
        return True

    def flow(self, amount: Decimal) -> None:
        self.day_start += amount
        self.hwm += amount

    def update(self, now: datetime, equity: Decimal, cfg: RiskConfig) -> list[str]:
        """Apply a fresh valuation. Returns the events that occurred."""
        out = []
        if self.halt_until is not None and now >= self.halt_until:
            self.halt_until = None
            out.append("DAILY_HALT_EXPIRED")
        if equity > self.hwm:
            self.hwm = equity
            out.append("NEW_HIGH")
        if self.halt_until is None and self.day_start > 0 and equity <= self.day_start * (1 - cfg.daily_loss_pct):
            self.halt_until = now + timedelta(hours=cfg.daily_halt_hours)
            out.append("DAILY_LOSS_HALT")
        if cfg.drawdown_halt_enabled and self.dd_since is None and self.hwm > 0 and equity <= self.hwm * (1 - cfg.drawdown_pct):
            self.dd_since = now
            out.append("DRAWDOWN_HALT")
        return out

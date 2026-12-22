"""Clocks. Replay and tests use VirtualClock; paper mode uses SystemClock."""
from __future__ import annotations

from datetime import datetime, timedelta

from .util import UTC


class VirtualClock:
    def __init__(self, start: datetime):
        self._now = start

    def now(self) -> datetime:
        return self._now

    def set(self, ts: datetime) -> None:
        if ts < self._now:
            raise ValueError(f"clock cannot move backwards: {ts} < {self._now}")
        self._now = ts

    def advance(self, delta: timedelta) -> None:
        self.set(self._now + delta)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC).replace(microsecond=0)

    def set(self, ts: datetime) -> None:  # real time cannot be set
        return None

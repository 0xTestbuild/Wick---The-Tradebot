"""Venue calendars and the published review schedule.

XNYS   exchange sessions with holidays and early closes (exchange_calendars)
CRYPTO continuous UTC days
FX     broker sessions 17:00 to 17:00 New York, Monday to Friday trade dates. Trade dates 25 December and
       1 January are treated as closed. This is a documented approximation of the broker's holiday hours.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from .util import UTC

BAR = timedelta(minutes=30)
REVIEW_LEAD = timedelta(minutes=30)
FIRST, LAST = date(2015, 1, 1), date(2030, 12, 31)


@dataclass(frozen=True, slots=True)
class Session:
    index: int
    label: date
    open: datetime
    close: datetime


class VenueCalendar:
    def __init__(self, name: str, tz: str, sessions: list[tuple[date, datetime, datetime]]):
        self.name = name
        self.tz = ZoneInfo(tz)
        self.sessions = [Session(i, *s) for i, s in enumerate(sessions)]
        self._labels = [s.label for s in self.sessions]
        self._opens = [s.open for s in self.sessions]
        self._reviews = [self._review(s) for s in self.sessions]

    @staticmethod
    def _review(s: Session) -> datetime:
        """End of the last completed 30 minute bar that ends at least 30 minutes before the boundary."""
        n = (s.close - REVIEW_LEAD - s.open) // BAR
        return s.open + n * BAR

    # --- lookup ---
    def review_time(self, s: Session) -> datetime:
        return self._reviews[s.index]

    def session_at(self, ts: datetime) -> Session | None:
        """Session with open <= ts < close, or None when the venue is closed."""
        i = bisect_right(self._opens, ts) - 1
        if i >= 0 and ts < self.sessions[i].close:
            return self.sessions[i]
        return None

    def last_session_opened(self, ts: datetime) -> Session:
        return self.sessions[bisect_right(self._opens, ts) - 1]

    def is_open(self, ts: datetime) -> bool:
        return self.session_at(ts) is not None

    def next_open(self, ts: datetime) -> datetime:
        i = bisect_left(self._opens, ts)
        return self._opens[i]

    def offset(self, s: Session, n: int) -> Session:
        return self.sessions[s.index + n]

    def on_or_after(self, d: date) -> Session:
        return self.sessions[bisect_left(self._labels, d)]

    def on_or_before(self, d: date) -> Session:
        return self.sessions[bisect_right(self._labels, d) - 1]

    def session_for_label(self, d: date) -> Session | None:
        i = bisect_left(self._labels, d)
        return self.sessions[i] if i < len(self._labels) and self._labels[i] == d else None

    def is_first_of_month(self, s: Session) -> bool:
        return s.index == 0 or self.sessions[s.index - 1].label.month != s.label.month

    def is_first_of_year(self, s: Session) -> bool:
        return s.index == 0 or self.sessions[s.index - 1].label.year != s.label.year

    def next_review(self, ts: datetime, kind: str = "session") -> datetime:
        """First scheduled scan strictly after ts, for kind session, month or year."""
        i = bisect_right(self._reviews, ts)
        while i < len(self.sessions):
            s = self.sessions[i]
            if kind == "session" or (kind == "month" and self.is_first_of_month(s)) or (
                    kind == "year" and self.is_first_of_year(s)):
                return self._reviews[i]
            i += 1
        raise ValueError("beyond calendar range")

    def between(self, start: datetime, end: datetime) -> list[Session]:
        """Sessions whose review time is within [start, end]."""
        a, b = bisect_left(self._reviews, start), bisect_right(self._reviews, end)
        return self.sessions[a:b]

    def holidays_between(self, a: date, b: date) -> list[date]:
        """Weekdays inside [a, b] without a session."""
        labels, out, d = set(self._labels), [], a
        while d <= b:
            if d.weekday() < 5 and d not in labels:
                out.append(d)
            d += timedelta(days=1)
        return out


def _crypto() -> VenueCalendar:
    out, d = [], FIRST
    while d <= LAST:
        o = datetime(d.year, d.month, d.day, tzinfo=UTC)
        out.append((d, o, o + timedelta(days=1)))
        d += timedelta(days=1)
    return VenueCalendar("CRYPTO", "UTC", out)


def _fx() -> VenueCalendar:
    ny, out, d = ZoneInfo("America/New_York"), [], FIRST
    while d <= LAST:
        if d.weekday() < 5 and (d.month, d.day) not in ((12, 25), (1, 1)):
            p = d - timedelta(days=1)
            o = datetime(p.year, p.month, p.day, 17, tzinfo=ny).astimezone(UTC)
            c = datetime(d.year, d.month, d.day, 17, tzinfo=ny).astimezone(UTC)
            out.append((d, o, c))
        d += timedelta(days=1)
    return VenueCalendar("FX", "America/New_York", out)


def _xnys() -> VenueCalendar:
    import exchange_calendars as xc
    cal = xc.get_calendar("XNYS", start=FIRST.isoformat(), end=LAST.isoformat())
    out = [(lbl.date(), r.open.to_pydatetime().astimezone(UTC), r.close.to_pydatetime().astimezone(UTC))
           for lbl, r in zip(cal.schedule.index, cal.schedule.itertuples())]
    return VenueCalendar("XNYS", "America/New_York", out)


@lru_cache(maxsize=None)
def get_calendar(name: str) -> VenueCalendar:
    return {"CRYPTO": _crypto, "FX": _fx, "XNYS": _xnys}[name]()

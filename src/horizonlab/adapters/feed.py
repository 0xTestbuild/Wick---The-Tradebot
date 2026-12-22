"""Polling market data feed with reconnects. It records duplicate, missing, late and corrected bars and the age of inputs.

A closed market is reported as CLOSED, a venue that does not answer as DISCONNECTED, and old data in an open market as STALE.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

import pandas as pd

from ..calendars import get_calendar
from ..config import INSTRUMENTS
from ..data.cache import ParquetCache, coverage
from ..market import CorporateAction, InstrumentData
from ..models import BrokerReject, BrokerTimeout, Quote
from ..util import D, epoch, from_epoch, iso
from .common import Bar

MAX_BACKOFF = timedelta(minutes=5)


def frame(bars: list[Bar]) -> pd.DataFrame:
    cols = ["open_ts", "close_ts", "open", "high", "low", "close", "volume"]
    d: dict[str, list] = {"open_ts": [b.open_ts for b in bars], "close_ts": [b.close_ts for b in bars]}
    d |= {k: [float(getattr(b, k)) for b in bars] for k in cols[2:]}
    if bars and bars[0].bid_open is not None:
        d |= {k: [float(getattr(b, k)) for b in bars] for k in ("bid_open", "ask_open", "bid_close", "ask_close")}
    return pd.DataFrame(d)


def in_session(symbol: str, bars: list[Bar]) -> list[Bar]:
    """Regular session bars on the half hour grid. Alpaca also returns pre-market and after-hours bars; signals and daily bars must not see them."""
    cal = get_calendar(INSTRUMENTS[symbol].calendar)
    return [b for b in bars if b.open_ts % 1800 == 0 and cal.is_open(from_epoch(b.open_ts))]


def ingest_by_month(cache: ParquetCache, source: str, symbol: str, bars: list[Bar], meta: dict[str, Any], now: datetime) -> dict[str, int]:
    tot = {"added": 0, "duplicates": 0, "late": 0, "corrections": 0}
    if not bars:
        return tot
    df = frame(bars)
    for m, g in df.groupby((df["close_ts"] - 1).map(lambda t: f"{from_epoch(int(t)):%Y-%m}")):
        r = cache.ingest(source, symbol, "30m", str(m), g.reset_index(drop=True), meta, now)
        for k in tot:
            tot[k] += getattr(r, k)
    return tot


@dataclass
class SymbolFeed:
    symbol: str
    status: str = "STARTING"
    quote: Quote | None = None
    counts: dict[str, int] = field(default_factory=lambda: {"bars": 0, "duplicates": 0, "late": 0, "corrections": 0, "missing": 0, "reconnects": 0, "errors": 0})
    failures: int = 0
    retry_at: datetime | None = None
    last_error: str = ""


class PollingFeed:
    """Quotes and completed bars of one venue, stored through the Parquet cache so that a restart continues where it stopped."""

    def __init__(self, venue: Any, cache: ParquetCache, source: str, symbols: list[str], history_days: int, now: Callable[[], datetime]):
        self.venue, self.cache, self.source, self.now, self.history_days = venue, cache, source, now, history_days
        self.symbols = symbols
        self.state = {s: SymbolFeed(s) for s in symbols}
        self.actions: dict[str, tuple[CorporateAction, ...]] = {}

    def _guarded(self, s: str, fn: Callable[[], Any]) -> Any:
        """Run one request. After a failure the next attempt waits longer; the first success counts as a reconnect."""
        st, now = self.state[s], self.now()
        if st.retry_at and now < st.retry_at:
            return None
        try:
            out = fn()
        except (BrokerTimeout, BrokerReject) as e:
            st.failures += 1
            st.counts["errors"] += 1
            st.last_error, st.status = str(e), "DISCONNECTED"
            st.retry_at = now + min(MAX_BACKOFF, timedelta(seconds=5 * 2 ** (st.failures - 1)))
            return None
        if st.failures:
            st.counts["reconnects"] += 1
        st.failures, st.retry_at = 0, None
        return out

    def poll_quote(self, s: str) -> Quote | None:
        st = self.state[s]
        q = self._guarded(s, lambda: self.venue.quote(s))
        if q is not None and (st.quote is None or q.ts >= st.quote.ts):     # an older quote never replaces a newer one
            st.quote = q
        return st.quote

    def fetch_bars(self, s: str) -> list[int]:
        """New completed bars. Returns their close times, oldest first."""
        now, st = self.now(), self.state[s]
        df = self.cache.load(self.source, s, "30m")
        last = int(df["close_ts"].max()) if df is not None and len(df) else None
        start = from_epoch(last - 3 * 1800) if last else now - timedelta(days=self.history_days)       # overlap exposes duplicates and corrections
        bars = self._guarded(s, lambda: self.venue.bars(s, start, now))
        if bars is None:
            return []
        done = in_session(s, [b for b in bars if b.close_ts <= epoch(now)])
        r = ingest_by_month(self.cache, self.source, s, done, {"provider": self.source, "symbol": s, "price": "trade or mid price, 30 minutes", "access": "account data feed"}, now)
        for k, v in (("bars", "added"), ("late", "late"), ("corrections", "corrections"), ("duplicates", "duplicates")):
            st.counts[k] += r[v]
        new = sorted({b.close_ts for b in done if last is None or b.close_ts > last})
        if last and new:
            miss = coverage(s, pd.DataFrame({"close_ts": new}), from_epoch(last), from_epoch(new[-1]))["missing_bars"]
            st.counts["missing"] += miss
        return new

    def data(self, s: str) -> InstrumentData | None:
        df = self.cache.load(self.source, s, "30m")
        if df is None or not len(df):
            return None
        return InstrumentData(s, df[df["open_ts"] % 1800 == 0], self.actions.get(s, ()), source=self.source, synthetic=False, access="account data feed")

    def refresh_actions(self, s: str, start: datetime) -> None:
        f = getattr(self.venue, "corporate_actions", None)
        if f is None:
            return
        acts = self._guarded(s, lambda: f(s, start, self.now()))
        if acts is not None:
            self.actions[s] = tuple(CorporateAction(a["kind"], a["ex_date"], D(a["amount"]), a.get("pay_date"), a.get("source", self.source)) for a in acts)

    def status(self, s: str, max_age: float) -> dict[str, Any]:
        st, now = self.state[s], self.now()
        is_open = get_calendar(INSTRUMENTS[s].calendar).is_open(now)
        age = st.quote.age(now) if st.quote else None
        st.status = "DISCONNECTED" if st.failures else "CLOSED" if not is_open else "OK" if age is not None and age <= max_age else "STALE"
        return {"status": st.status, "quote_age_s": age, "quote_at": iso(st.quote.ts) if st.quote else None, "market_open": is_open, "last_error": st.last_error, **st.counts}

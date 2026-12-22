"""Historical 30 minute bars from the two venues that need an account: SPY from Alpaca, EUR_USD from OANDA.

Binance history comes from the public archive (data/binance_archive.py). A missing credential or a blocked host raises; nothing
is ever replaced by generated prices. Alpaca bars are stored raw. Splits and dividends are stored beside them and applied by
date, so a bar never knows a later corporate action. The study reads this cache through research.study.load_other.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..data.cache import ParquetCache, coverage
from ..util import UTC, from_epoch, iso, parse_iso
from .common import Venue
from .feed import in_session, ingest_by_month

SYMBOL = {"alpaca": "SPY", "oanda": "EUR_USD"}
META = {
    "alpaca": {"provider": "Alpaca Market Data API v2", "license": "Alpaca market data agreement, personal use, no redistribution",
               "price_type": "trades, raw (not adjusted), regular session only"},
    "oanda": {"provider": "OANDA v20 REST API, practice endpoint", "license": "OANDA API agreement, personal use, no redistribution",
              "price_type": "mid with bid and ask at open and close"},
}


def fetch(venue: Venue, cache: ParquetCache, symbol: str, start: datetime, end: datetime, now: datetime, *, feed: str = "sip") -> dict[str, Any]:
    """Incremental. Months already stored are not requested again; if the cache starts later than asked, the whole span is requested."""
    source, extra, kw = venue.name, {}, {}
    old = cache.load(source, symbol, "30m")
    begin = first = start
    if old is not None and len(old):
        asked = cache.manifest(source, symbol, "30m").get("requested_from")
        if asked and asked <= iso(start):
            first, begin = parse_iso(asked), max(start, from_epoch(int(old["close_ts"].iloc[-1])))
    if source == "alpaca":
        kw = {"feed": feed}
        extra = {"feed": feed, "corporate_actions": venue.corporate_actions(symbol, first, end)}         # the whole stored span, so none is lost
    raw = venue.bars(symbol, begin, end, **kw) if begin < end else []
    bars = in_session(symbol, raw)
    counts = ingest_by_month(cache, source, symbol, bars, META[source] | extra | {"requested_from": iso(first)}, now)
    df = cache.load(source, symbol, "30m")
    if df is None:
        raise RuntimeError(f"{source} returned no regular session bars for {symbol}")
    return {"symbol": symbol, "source": source, "requested": [iso(begin.astimezone(UTC)), iso(end.astimezone(UTC))], "outside_session_dropped": len(raw) - len(bars),
            **counts, "coverage": coverage(symbol, df, start, end)}

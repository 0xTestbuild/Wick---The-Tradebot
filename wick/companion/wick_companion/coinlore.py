"""Prices of the ten coins from CoinLore: one average over many exchanges, renewed every few minutes, and completed days of the last year.

CoinLore's page for programmers allows commercial apps without a key and asks for a visible "Data provided by CoinLore" with a link. It also
asks for no more than about one request a second. There is no bid and ask, and there are no bars shorter than a day.
https://www.coinlore.com/cryptocurrency-data-api
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import numpy as np

from .rules import Bars

API = "https://api.coinlore.net/api/v2/"
DAYS = 365                      # the longest history that CoinLore gives
# Fixed numbers, because a short name such as UNI can belong to more than one coin
IDS = {"BTC/USD": "90", "ETH/USD": "80", "SOL/USD": "48543", "LTC/USD": "1", "LINK/USD": "2751", "DOGE/USD": "2", "AVAX/USD": "44883", "BCH/USD": "2321", "UNI/USD": "47305", "AAVE/USD": "46018"}


def _number(x: Any) -> Decimal:
    """A price above zero, or a ValueError."""
    try:
        p = Decimal(str(x))
    except ArithmeticError:
        raise ValueError("not a price") from None
    if not p.is_finite() or p <= 0:
        raise ValueError("not a price")
    return p


def prices(symbols: list[str] | tuple[str, ...], get: Callable[..., bytes]) -> dict[str, tuple[Decimal, datetime]]:
    """The latest price of each coin and CoinLore's own time for it, in one request. A coin without a good price is left out."""
    ids = {IDS[s]: s for s in symbols if s in IDS}
    if not ids:
        return {}
    m = json.loads(get(API + "price/?ids=" + ",".join(ids)))
    at = datetime.fromisoformat(m["meta"]["synced_at"].replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise ValueError("a time without its zone")
    out = {}
    for i, s in ids.items():
        x = (m.get("data") or {}).get(i)
        try:
            if x["id"] == i and x["symbol"] == s.split("/")[0]:
                out[s] = _number(x["prices"]["USD"]), at
        except (KeyError, TypeError, ValueError):
            pass
    return out


def days(symbol: str, get: Callable[..., bytes], now: Callable[[], datetime]) -> Bars | None:
    """The completed UTC days, oldest first, without a gap up to the newest one. None when CoinLore has none."""
    m = json.loads(get(f"{API}coin/ohlcv/?coin={IDS[symbol]}&limit={DAYS}"))
    if m["meta"]["coin_id"] != IDS[symbol] or m["meta"]["interval"] != "1d":
        raise ValueError("another coin or another bar than asked for")
    today = f"{now().astimezone(timezone.utc):%Y-%m-%d}"
    rows: dict[str, tuple[float, float, float]] = {}
    for r in m.get("data") or []:
        if (day := r["time"][:10]) >= today:                        # the running day is not complete
            continue
        try:
            o, h, l, c = (float(_number(r[k])) for k in ("open", "high", "low", "close"))
        except ValueError:
            continue
        rows[day] = max(o, h, l, c), min(o, h, l, c), c             # as an average of many exchanges, the first price can lie outside high and low
    have = sorted(rows)
    for n in range(len(have) - 1, 0, -1):                           # a rule counts bars as days, so a missing day ends the history there
        if datetime.fromisoformat(have[n]) - datetime.fromisoformat(have[n - 1]) != timedelta(days=1):
            have = have[n:]
            break
    return Bars(have, *(np.array([rows[d][k] for d in have]) for k in range(3))) if have else None

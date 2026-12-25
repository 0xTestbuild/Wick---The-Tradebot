"""CoinLore's prices, from recorded shapes of its answers with invented numbers. Offline."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from wick_companion import coinlore
from wick_companion.bots import CRYPTO

NOW = datetime(2026, 12, 25, 20, 5, tzinfo=timezone.utc)


def price(i, symbol, usd):
    return {"id": i, "symbol": symbol, "name": symbol, "nameid": symbol.lower(), "prices": {"USD": usd}}


def day(n, o="10", h="12", l="9", c="11"):
    return {"time": f"{NOW - timedelta(days=n):%Y-%m-%d}T00:00:00Z", "open": o, "high": h, "low": l, "close": c, "volume": "5"}


def history(rows, i="90", interval="1d"):
    return lambda url: json.dumps({"data": rows, "meta": {"coin_id": i, "interval": interval, "limit": 365}}).encode()


def test_every_coin_has_its_own_fixed_number():
    assert set(coinlore.IDS) == set(CRYPTO) and len(set(coinlore.IDS.values())) == len(CRYPTO)


def test_prices_come_in_one_request_with_the_sources_time():
    asked = []

    def get(url):
        asked.append(url)
        return json.dumps({"data": {"90": price("90", "BTC", "49460.392105263"), "80": price("80", "ETH", "0"), "1": price("1", "XYZ", "41")}, "meta": {"synced_at": "2026-12-25T20:05:02Z", "vs": ["USD"], "not_found": ["48543"]}}).encode()
    out = coinlore.prices(["BTC/USD", "ETH/USD", "LTC/USD", "SOL/USD", "EUR/USD"], get)
    assert asked == ["https://api.coinlore.net/api/v2/price/?ids=90,80,1,48543"]
    assert out == {"BTC/USD": (Decimal("49460.392105263"), datetime(2026, 12, 25, 20, 5, 2, tzinfo=timezone.utc))}        # no price of zero, no other coin, nothing invented
    assert coinlore.prices(["EUR/USD"], get) == {} and len(asked) == 1


def test_days_are_complete_and_oldest_first():
    b = coinlore.days("BTC/USD", history([day(0), day(1, o="13"), day(2), day(3)]), lambda: NOW)
    assert b.day == ["2026-12-22", "2026-12-23", "2026-12-24"] and b.c.tolist() == [11, 11, 11] and b.h.tolist() == [12, 12, 13] and b.l.tolist() == [9, 9, 9]


def test_a_missing_or_broken_day_ends_the_history():
    assert coinlore.days("BTC/USD", history([day(1), day(2), day(4), day(5)]), lambda: NOW).day == ["2026-12-23", "2026-12-24"]
    assert coinlore.days("BTC/USD", history([day(1), day(2, c="nan"), day(3)]), lambda: NOW).day == ["2026-12-24"]
    assert coinlore.days("BTC/USD", history([]), lambda: NOW) is None


def test_an_answer_about_something_else_is_refused():
    for bad in (history([day(1)], i="80"), history([day(1)], interval="1h")):
        with pytest.raises(ValueError):
            coinlore.days("BTC/USD", bad, lambda: NOW)

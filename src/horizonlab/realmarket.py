"""Genuine market prices for the Market section of the control page, each with its source and time.

They are for the owner's eyes only: the bot never trades on them and nothing is stored. Crypto comes from Binance's public
market data, currencies from the European Central Bank. Neither needs a key. When a source cannot be reached the page says so.
"""
from __future__ import annotations

import threading
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import Any, Callable

import requests

CRYPTO = {"BTCUSDT": "BTC/USDT", "ETHUSDT": "ETH/USDT", "SOLUSDT": "SOL/USDT", "XRPUSDT": "XRP/USDT", "BNBUSDT": "BNB/USDT"}
PAIRS = {"EUR/USD": ("USD", None), "GBP/USD": ("USD", "GBP"), "USD/JPY": ("JPY", "USD"), "USD/CHF": ("CHF", "USD"), "AUD/USD": ("USD", "AUD"), "USD/CAD": ("CAD", "USD")}
BINANCE, ECB = "https://data-api.binance.vision/api/v3", "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
STOCKS = "Stock prices need a data account of your own, for example a free Alpaca account. With its key on this computer, start the bot for Alpaca, and its prices appear under the prices the bot is using."


def crypto(get: Callable[..., Any], line: Callable[[str], list[float]]) -> dict[str, Any]:
    rows = []
    t = {x["symbol"]: x for x in get(f"{BINANCE}/ticker/24hr", {"symbols": "[" + ",".join(f'"{s}"' for s in CRYPTO) + "]"}).json()}
    for s, name in CRYPTO.items():
        x = t[s]
        rows.append({"symbol": name, "price": float(x["lastPrice"]), "change": float(x["priceChangePercent"]), "low": float(x["lowPrice"]), "high": float(x["highPrice"]), "line": [*line(s), float(x["lastPrice"])]})
    at = max(int(x["closeTime"]) for x in t.values())
    return {"title": "Crypto", "source": "Binance public market data", "url": "https://www.binance.com/en/markets", "at": datetime.fromtimestamp(at / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": "Last trade. Change, low and high of the last 24 hours.", "rows": rows}


def currencies(get: Callable[..., Any]) -> dict[str, Any]:
    days = []
    for day in ET.fromstring(get(ECB, None).content).iter():
        if "time" in day.attrib:
            days.append((day.attrib["time"], {x.attrib["currency"]: float(x.attrib["rate"]) for x in day}))
    days = sorted(days)[-30:]
    rows = []
    for name, (quote, base) in PAIRS.items():
        line = [r[quote] / (r[base] if base else 1) for _, r in days]
        rows.append({"symbol": name, "price": round(line[-1], 5), "change": (line[-1] / line[-2] - 1) * 100, "low": min(line), "high": max(line), "line": [round(x, 5) for x in line]})
    return {"title": "Currencies", "source": "European Central Bank reference rates", "url": "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html",
            "at": days[-1][0], "daily": True, "note": "One rate for each working day, not a trading price. Change since the working day before, low and high of 30 working days. Pairs without the euro are calculated from the euro rates.", "rows": rows}


class RealMarket:
    """Asks a source only when the page wants to see it, and not more often than its data changes."""

    def __init__(self, get: Callable[..., Any] | None = None, tick: Callable[[], float] = time.monotonic):
        self.get, self.tick, self.lock = get or self._get, tick, threading.Lock()
        self.session = requests.Session()
        self.lines: dict[str, tuple[float, list[float]]] = {}
        self.kept: dict[str, tuple[float, dict[str, Any]]] = {}

    def _get(self, url: str, params: Any) -> requests.Response:
        r = self.session.get(url, params=params, timeout=8, allow_redirects=False)
        r.raise_for_status()
        if r.status_code != 200:
            raise ValueError("unexpected answer")
        return r

    def _line(self, s: str) -> list[float]:
        """Closing prices of the last 23 complete hours, asked again every ten minutes."""
        if s not in self.lines or self.tick() - self.lines[s][0] > 600:
            self.lines[s] = self.tick(), [float(k[4]) for k in self.get(f"{BINANCE}/klines", {"symbol": s, "interval": "1h", "limit": 24}).json()][:-1]
        return self.lines[s][1]

    def _part(self, name: str, fn: Callable[..., dict[str, Any]], every_s: float) -> dict[str, Any]:
        t, old = self.kept.get(name, (None, None))
        if t is not None and self.tick() - t < (30 if old and old.get("error") else every_s):
            return old                                                      # type: ignore[return-value]
        try:
            new = fn(self.get)
        except (requests.RequestException, ValueError, KeyError, IndexError, ET.ParseError):
            new = ({k: v for k, v in old.items() if k != "error"} if old else {"title": name, "rows": []}) | {"error": "The source did not answer. " + ("The prices below are the last ones received." if old and old["rows"] else "No price is shown.")}
        self.kept[name] = (self.tick(), new)
        return new

    def read(self) -> dict[str, Any]:
        with self.lock:
            return {"groups": [self._part("Crypto", lambda get: crypto(get, self._line), 4), self._part("Currencies", currencies, 3600), {"title": "Stocks", "rows": [], "error": STOCKS}]}

"""Real market prices, fetched by the owner's own computer. Every price keeps its source and its time.

- Currencies: euro reference rates of the European Central Bank, once per working day. Not tradable prices, so practice trades add an assumed spread.
- Crypto: Alpaca, live bid and ask. Works without an account.
- Stocks: Alpaca with the owner's own free account. The free data comes from the IEX exchange, a part of the US market.

When a source does not answer, the app says so. It never fills a gap with invented prices.
"""
from __future__ import annotations

import csv
import io
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import certifi
import numpy as np

from .bots import kind
from .rules import Bars

D = Decimal
ECB = "https://www.ecb.europa.eu/stats/eurofxref/"
ALPACA = "https://data.alpaca.markets/"
SOURCES = {
    "fx": {"name": "European Central Bank, euro reference rates", "url": "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html", "note": "Published once per working day at about 16:00 Central European Time. For information, not a price you can trade at. Free on the ECB's website. It gives rates per euro; Wick divides them to get pounds and Australian dollars in US dollars."},
    "crypto": {"name": "Alpaca crypto market data", "url": "https://docs.alpaca.markets/docs/about-market-data-api", "note": "Live bid and ask on Alpaca's crypto venue."},
    "stock": {"name": "Alpaca stock data, IEX exchange", "url": "https://docs.alpaca.markets/docs/about-market-data-api", "note": "Live bid and ask on IEX, one of the US exchanges. Needs your free Alpaca account."},
}
NY = ZoneInfo("America/New_York")
MAX_AGE = {"crypto": 120, "stock": 120, "fx": 5 * 86400}


@dataclass(frozen=True)
class Quote:
    bid: Decimal
    ask: Decimal
    at: datetime                    # the time the source gives
    source: str

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2


class NeedsKey(RuntimeError):
    pass


def trust() -> ssl.SSLContext:
    """The system's certificates and Mozilla's list, because an installed app may not find the former."""
    c = ssl.create_default_context()
    c.load_verify_locations(certifi.where())
    return c


def fetch(url: str, headers: dict[str, str] | None = None) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("only https")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Wick-Companion", **(headers or {})}), timeout=20, context=trust()) as r:
        return r.read(20_000_000)


def when(s: str) -> datetime:
    return datetime.fromisoformat(s.split(".")[0].rstrip("Z") + "+00:00")


class Feeds:
    """Reads in the background, so a slow network never delays a stop or a pause."""

    def __init__(self, key: Callable[[], tuple[str, str] | None] = lambda: None, get: Callable[..., bytes] = fetch, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.key, self.get, self.now = key, get, now
        self.quotes: dict[str, Quote] = {}
        self.bars: dict[str, Bars] = {}
        self.problem: dict[str, str] = {}          # by kind of market
        self.symbols: tuple[str, ...] = ()
        self.open: bool | None = None
        self._due: dict[tuple[str, str], float] = {}
        self._stop = threading.Event()
        self._wake = threading.Event()

    # --- reading ---
    def _ecb(self) -> None:
        rows = list(csv.DictReader(io.StringIO(zipfile.ZipFile(io.BytesIO(self.get(ECB + "eurofxref-hist.zip"))).read("eurofxref-hist.csv").decode())))[:2600][::-1]
        for s in ("EUR/USD", "GBP/USD", "AUD/USD"):
            a = s[:3]
            days, px = [], []
            for r in rows:
                usd, x = r["USD"], "1" if a == "EUR" else r[a]
                if usd not in ("", "N/A") and x not in ("", "N/A"):
                    days.append(r["Date"])
                    px.append(D(usd) / D(x))
            c = np.array([float(p) for p in px])
            at = datetime.fromisoformat(days[-1] + "T16:00:00").replace(tzinfo=ZoneInfo("Europe/Berlin")).astimezone(timezone.utc)
            p = px[-1].quantize(D("0.00001"))
            self.bars[s], self.quotes[s] = Bars(days, c, c, c), Quote(p, p, at, "fx")

    def _headers(self) -> dict[str, str]:
        k = self.key()
        if not k:
            raise NeedsKey("Stock prices need your free Alpaca account. Add its key under Connections.")
        return {"APCA-API-KEY-ID": k[0], "APCA-API-SECRET-KEY": k[1]}

    def _alpaca(self, k: str, what: str, syms: list[str]) -> None:
        h = self._headers() if k == "stock" else {}
        q = {"symbols": ",".join(syms)}
        base = ALPACA + ("v2/stocks/" if k == "stock" else "v1beta3/crypto/us/")
        if k == "stock":
            q["feed"] = "iex"
        if what == "quotes":
            url = base + ("quotes/latest?" if k == "stock" else "latest/quotes?") + urllib.parse.urlencode(q)
            for s, x in (json.loads(self.get(url, h), parse_float=D, parse_int=D).get("quotes") or {}).items():
                if s in syms and x["bp"] > 0 and x["ap"] >= x["bp"]:
                    self.quotes[s] = Quote(D(x["bp"]), D(x["ap"]), when(x["t"]), k)
            return
        q |= {"timeframe": "1Day", "start": f"{self.now() - timedelta(days=2200):%Y-%m-%d}", "limit": "10000"}
        if k == "stock":
            q["adjustment"] = "all"
        rows: dict[str, list[dict]] = {}
        for _ in range(20):
            m = json.loads(self.get(base + "bars?" + urllib.parse.urlencode(q), h))
            for s, x in (m.get("bars") or {}).items():
                rows.setdefault(s, []).extend(x)
            if not m.get("next_page_token"):
                break
            q["page_token"] = m["next_page_token"]
        today = f"{self.now().astimezone(NY if k == 'stock' else timezone.utc):%Y-%m-%d}"
        for s in syms:
            x = [r for r in rows.get(s, []) if r["t"][:10] < today]            # the running day is not complete
            if x:
                self.bars[s] = Bars([r["t"][:10] for r in x], *(np.array([float(r[f]) for r in x]) for f in "hlc"))

    def refresh(self) -> None:
        """Fetch what is due. Prices often, history rarely, and slower after an error."""
        t = time.monotonic()
        for k in ("fx", "crypto", "stock"):
            syms = [s for s in self.symbols if kind(s) == k]
            if not syms:
                continue
            for what, every in ((("all", 3600),) if k == "fx" else (("bars", 1800), ("quotes", 5 if k == "crypto" else 10))):
                tag = (k, what)
                if t < self._due.get(tag, 0):
                    continue
                self._due[tag] = t + every
                try:
                    self._ecb() if k == "fx" else self._alpaca(k, what, syms)
                    self.problem.pop(k, None)
                except NeedsKey as e:
                    self.problem[k] = str(e)
                except urllib.error.HTTPError as e:
                    self.problem[k] = "Alpaca did not accept the key. Check it under Connections." if e.code in (401, 403) else f"{SOURCES[k]['name']} answered with error {e.code}"
                    self._due[tag] = t + max(every, 60)
                except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                    self.problem[k] = f"No answer from {SOURCES[k]['name']}. Is the internet working?"
                    self._due[tag] = t + min(every, 30)

    def watch(self, symbols: tuple[str, ...]) -> None:
        self.symbols = symbols
        self.again()

    def again(self) -> None:
        self._due.clear()
        self._wake.set()

    def start(self) -> None:
        def loop() -> None:
            while not self._stop.is_set():
                self._wake.clear()
                self.refresh()
                self._wake.wait(2)
        threading.Thread(target=loop, daemon=True, name="prices").start()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()

    # --- answers ---
    def why_not(self, s: str) -> str:
        """Why this price cannot be used for a trade now, or an empty text."""
        k, q = kind(s), self.quotes.get(s)
        if q is None:
            return self.problem.get(k) or "Waiting for the first price"
        now = self.now()
        if k == "stock":
            n = now.astimezone(NY)
            if n.weekday() > 4 or not (9, 30) <= (n.hour, n.minute) < (16, 0):
                return "The stock market is closed"
        if (now - q.at).total_seconds() > MAX_AGE[k]:
            return "The stock market is closed or the price is old" if k == "stock" else "The price is too old"
        return ""

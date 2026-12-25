"""Real market prices, fetched by the owner's own computer. Every price keeps its source and its time.

- Currencies: euro reference rates of the European Central Bank, once per working day. Not tradable prices, so practice trades add an assumed spread.
- Crypto: Alpaca, live bid and ask. Works without an account.
- Stocks: Alpaca with the owner's own free account. The free data comes from the IEX exchange, a part of the US market.

When a source does not answer, the app says so. It never fills a gap with invented prices.
"""
from __future__ import annotations

import csv
import http.client
import io
import json
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import certifi
import numpy as np

from . import pace
from .bots import FX, kind
from .rules import Bars

D = Decimal
ECB = "https://www.ecb.europa.eu/stats/eurofxref/"
ALPACA = "https://data.alpaca.markets/"
SOURCES = {
    "fx": {"name": "European Central Bank, euro reference rates", "url": "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html", "note": "Published once per working day at about 16:00 Central European Time. For information, not a price you can trade at. Free on the ECB's website. It gives rates per euro; Wick divides them to get pounds, Australian and New Zealand dollars in US dollars."},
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


def alpaca_head(key: str, secret: str) -> dict[str, str]:
    """With a key, or with the token of a sign-in in the browser."""
    from .signin import SIGNED_IN
    return {"Authorization": f"Bearer {secret}"} if key == SIGNED_IN else {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def when(s: str) -> datetime:
    return datetime.fromisoformat(s.split(".")[0].rstrip("Z") + "+00:00")


AT_ONCE = 5


class Feeds:
    """Reads in the background, so a slow network never delays a stop or a pause."""

    def __init__(self, key: Callable[[], tuple[str, str] | None] = lambda: None, get: Callable[..., bytes] = fetch, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.key, self.get, self.now = key, get, now
        self.quotes: dict[str, Quote] = {}
        self.bars: dict[str, Bars] = {}            # completed days
        self.four: dict[str, Bars] = {}            # completed bars of four hours, crypto only
        self.hours: dict[str, Bars] = {}           # completed hours. Only a connected platform has them
        self.problem: dict[str, str] = {}          # by kind of market
        self.symbols: tuple[str, ...] = ()
        self.short = False                         # does the bot on duty look at bars of four hours?
        self.open: bool | None = None
        self._due: dict[tuple[str, str], float] = {}
        self.rounds = 0
        self._stop = threading.Event()
        self._wake = threading.Event()

    # --- reading ---
    def _ecb(self) -> None:
        rows = list(csv.DictReader(io.StringIO(zipfile.ZipFile(io.BytesIO(self.get(ECB + "eurofxref-hist.zip"))).read("eurofxref-hist.csv").decode())))[:2600][::-1]
        for s in FX:
            a = s[:3]
            days, px = [], []
            for r in rows:
                usd, x = r["USD"], "1" if a == "EUR" else r.get(a) or ""
                if usd not in ("", "N/A") and x not in ("", "N/A"):
                    days.append(r["Date"])
                    px.append(D(usd) / D(x))
            if not px:
                continue
            c = np.array([float(p) for p in px])
            at = datetime.fromisoformat(days[-1] + "T16:00:00").replace(tzinfo=ZoneInfo("Europe/Berlin")).astimezone(timezone.utc)
            p = px[-1].quantize(D("0.00001"))
            self.quotes[s] = Quote(p, p, at, "fx")
            self._keep(self.bars, s, Bars(days, c, c, c))

    @staticmethod
    def _keep(where: dict[str, Bars], s: str, b: Bars) -> None:
        """The same prices again stay the same object, so nothing is worked out twice."""
        a = where.get(s)
        if a is None or a.day != b.day or not np.array_equal(a.c, b.c):
            where[s] = b

    def _headers(self) -> dict[str, str]:
        k = self.key()
        if not k:
            raise NeedsKey("Stock prices need your free Alpaca account. Add its key under Connections.")
        return alpaca_head(*k)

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
        four = what == "four"
        start = f"{self.now() - timedelta(days=60 if four else 2200):%Y-%m-%d}"         # Alpaca sends bars of hours in very small pages, so 60 days must do
        if four and all(s in self.four for s in syms):
            start = max(start, min(self.four[s].day[-1] for s in syms)[:10])            # afterwards only what is new
        q |= {"timeframe": "4Hour" if four else "1Day", "start": start, "limit": "10000"}
        if k == "stock":
            q["adjustment"] = "all"
        rows: dict[str, list[dict]] = {}

        def pages(some: list[str]) -> None:
            p = {**q, "symbols": ",".join(some)}
            for _ in range(300):
                m = json.loads(self.get(base + "bars?" + urllib.parse.urlencode(p), h))
                for s, x in (m.get("bars") or {}).items():
                    if s in some:
                        rows.setdefault(s, []).extend(x)
                if not m.get("next_page_token"):
                    return
                p["page_token"] = m["next_page_token"]
            raise ValueError("more pages than expected")
        if four and start < f"{self.now() - timedelta(days=10):%Y-%m-%d}":
            with ThreadPoolExecutor(AT_ONCE) as pool:                                   # the first start needs about 90 small pages, and the owner waits
                list(pool.map(pages, [syms[i::AT_ONCE] for i in range(min(AT_ONCE, len(syms)))]))
        else:
            pages(syms)
        if four:
            end = f"{self.now() - timedelta(hours=4):%Y-%m-%dT%H:%M}"
            for s in syms:
                if x := [r for r in rows.get(s, []) if r["t"][:16] <= end]:             # the running bar is not complete
                    day, old = [r["t"][:16] for r in x], self.four.get(s)
                    n = sum(d < day[0] for d in old.day) if old else 0
                    self._keep(self.four, s, Bars([*(old.day[:n] if old else []), *day], *(np.r_[getattr(old, f)[:n] if old else [], [float(r[f]) for r in x]] for f in "hlc")))
            return
        today = f"{self.now().astimezone(NY if k == 'stock' else timezone.utc):%Y-%m-%d}"
        for s in syms:
            x = [r for r in rows.get(s, []) if r["t"][:10] < today]            # the running day is not complete
            if x:
                self._keep(self.bars, s, Bars([r["t"][:10] for r in x], *(np.array([float(r[f]) for r in x]) for f in "hlc")))

    def refresh(self) -> None:
        """Fetch what is due. Prices often, history rarely, and slower after an error."""
        t = pace.now()
        soon = min(1800, 14400 - self.now().timestamp() % 14400 + 40)       # new bars are read soon after they are complete
        for k in ("fx", "crypto", "stock"):
            syms = [s for s in self.symbols if kind(s) == k]
            if not syms:
                continue
            for what, every in ((("all", 3600),) if k == "fx" else (("quotes", 5 if k == "crypto" else 10), ("bars", soon), *((("four", soon),) if k == "crypto" and self.short else ()))):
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
                except (OSError, http.client.HTTPException, ValueError, KeyError, zipfile.BadZipFile):
                    self.problem[k] = f"No answer from {SOURCES[k]['name']}. Is the internet working?"
                    self._due[tag] = t + min(every, 30)

    def watch(self, symbols: tuple[str, ...], short: bool = False) -> None:
        self.symbols, self.short = symbols, short
        self.again()

    def again(self) -> None:
        self._due.clear()
        self._wake.set()

    def start(self) -> None:
        def loop() -> None:
            while not self._stop.is_set():
                pace.wait(self._stop)
                self._wake.clear()
                self.refresh()
                self.rounds += 1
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

"""Real market prices, fetched by the owner's own computer. Every price keeps its source and its time.

- Currencies: euro reference rates of the European Central Bank, once per working day. Not tradable prices, so practice trades add an assumed spread.
- Crypto: CoinLore, one average price over many exchanges, new every few minutes, and finished days of the last year. Works without an
  account. It has no bid and ask, so practice trades add an assumed spread.
- Stocks: switched off, see OFF. The code for Alpaca stays here and asks nothing until its terms allow it.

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
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import certifi
import numpy as np

from . import coinlore, pace
from .bots import FX, Bot, kind
from .rules import Bars

D = Decimal
ECB = "https://www.ecb.europa.eu/stats/eurofxref/"
ALPACA = "https://data.alpaca.markets/"
SOURCES = {
    "fx": {"name": "European Central Bank, euro reference rates", "url": "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html", "more": "Rates between other currencies are calculated by Wick from ECB data. For information only, not for real trades.", "note": "Published once per working day at about 16:00 Central European Time. For information, not a price you can trade at. Free on the ECB's website. It gives rates per euro; Wick divides them to get pounds, Australian and New Zealand dollars in US dollars."},
    "crypto": {"name": "CoinLore", "url": "https://www.coinlore.com/", "credit": "Data provided by CoinLore", "note": "An average over many exchanges, renewed every few minutes. Not a price you can trade at."},
    "stock": {"name": "Alpaca stock data, IEX exchange", "url": "https://docs.alpaca.markets/docs/about-market-data-api", "note": "Live bid and ask on IEX, one of the US exchanges. Needs your free Alpaca account."},
}
NY = ZoneInfo("America/New_York")
MAX_AGE = {"crypto": 900, "stock": 120, "fx": 5 * 86400}
# What has no source for now. Alpaca wants 30 days' written notice before an app that uses its service is offered to others.
# "stock": taking it out again, and AlpacaPaper back into platforms.PLATFORMS, switches shares and funds on.
# "4h": bars of four hours for coins, which Keycap Cat and Vault Drake trade by. Whoever finds a permitted source fills Feeds.four.
OFF = {"stock", "4h"}
SOON = "Prices coming back soon"


def waits(bot: Bot, symbol: str) -> bool:
    """Does this bot have to wait here until its prices are back? What it holds keeps its stop as long as there is a price."""
    return kind(symbol) in OFF or bot.at(symbol).size in OFF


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


NEW_DAY = timedelta(minutes=10)     # so long after midnight UTC the finished day of the coins is asked for


class Feeds:
    """Reads in the background, so a slow network never delays a stop or a pause."""

    def __init__(self, key: Callable[[], tuple[str, str] | None] = lambda: None, get: Callable[..., bytes] = fetch, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.key, self.get, self.now = key, get, now
        self.quotes: dict[str, Quote] = {}
        self.bars: dict[str, Bars] = {}            # completed days
        self.four: dict[str, Bars] = {}            # completed bars of four hours. No source for now, see OFF
        self.hours: dict[str, Bars] = {}           # completed hours. Only a connected platform has them
        self.problem: dict[str, str] = {}          # by kind of market
        self.symbols: tuple[str, ...] = ()
        self.open: bool | None = None
        self._due: dict[tuple[str, str], float] = {}
        self.pause = 1.1                           # seconds between two requests for history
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

    def _coins(self, what: str, syms: list[str]) -> None:
        if what == "quotes":
            for s, (p, at) in coinlore.prices(syms, self.get).items():
                self.quotes[s] = Quote(p, p, at, "crypto")
            return
        newest = f"{self.now().astimezone(timezone.utc) - NEW_DAY - timedelta(days=1):%Y-%m-%d}"
        first = True
        for s in syms:
            if (old := self.bars.get(s)) and old.day[-1] >= newest:
                continue                                        # a finished day does not change, so it is read once
            if not first and self._stop.wait(self.pause):       # CoinLore asks for about one request a second at most
                return
            first = False
            if b := coinlore.days(s, self.get, lambda: self.now() - NEW_DAY):
                self._keep(self.bars, s, b)

    def _alpaca(self, what: str, syms: list[str]) -> None:
        h, k = self._headers(), "stock"
        q = {"symbols": ",".join(syms), "feed": "iex"}
        if what == "quotes":
            url = ALPACA + "v2/stocks/quotes/latest?" + urllib.parse.urlencode(q)
            for s, x in (json.loads(self.get(url, h), parse_float=D, parse_int=D).get("quotes") or {}).items():
                if s in syms and x["bp"] > 0 and x["ap"] >= x["bp"]:
                    self.quotes[s] = Quote(D(x["bp"]), D(x["ap"]), when(x["t"]), k)
            return
        q |= {"timeframe": "1Day", "start": f"{self.now() - timedelta(days=2200):%Y-%m-%d}", "limit": "10000", "adjustment": "all"}
        rows: dict[str, list[dict]] = {}
        for _ in range(300):
            m = json.loads(self.get(ALPACA + "v2/stocks/bars?" + urllib.parse.urlencode(q), h))
            for s, x in (m.get("bars") or {}).items():
                if s in syms:
                    rows.setdefault(s, []).extend(x)
            if not m.get("next_page_token"):
                break
            q["page_token"] = m["next_page_token"]
        else:
            raise ValueError("more pages than expected")
        today = f"{self.now().astimezone(NY):%Y-%m-%d}"
        for s in syms:
            x = [r for r in rows.get(s, []) if r["t"][:10] < today]            # the running day is not complete
            if x:
                self._keep(self.bars, s, Bars([r["t"][:10] for r in x], *(np.array([float(r[f]) for r in x]) for f in "hlc")))

    def refresh(self) -> None:
        """Fetch what is due. Prices often, history rarely, and slower after an error."""
        t = pace.now()
        left = (NEW_DAY.total_seconds() - self.now().timestamp()) % 86400 + 5
        soon = min(1800, left)                      # a new day is read soon after it is complete
        for k in ("fx", "crypto", "stock"):
            syms = [s for s in self.symbols if kind(s) == k]
            if not syms or k in OFF:
                continue
            for what, every in ((("all", 3600),) if k == "fx" else (("quotes", 60 if k == "crypto" else 10), ("bars", soon))):
                tag = (k, what)
                if t < self._due.get(tag, 0):
                    continue
                self._due[tag] = t + every
                try:
                    self._ecb() if k == "fx" else self._coins(what, syms) if k == "crypto" else self._alpaca(what, syms)
                    self.problem.pop(k, None)
                except NeedsKey as e:
                    self.problem[k] = str(e)
                except urllib.error.HTTPError as e:
                    self.problem[k] = "Alpaca did not accept the key. Check it under Connections." if k == "stock" and e.code in (401, 403) else f"{SOURCES[k]['name']} answered with error {e.code}"
                    self._due[tag] = t + max(every, 300 if e.code == 429 else 60)
                except (OSError, http.client.HTTPException, ValueError, KeyError, zipfile.BadZipFile):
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
        if k in OFF:
            return SOON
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

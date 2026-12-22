"""Shared safety layer of every venue adapter: endpoint allowlist, timeouts, secret redaction and read retries.

GuardedTransport sits below alpaca-py, ccxt and the plain OANDA client, so no library can reach a host that the mode does
not allow, whatever URL it was configured with. Order submissions are never retried here.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable, TypeVar
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter

from ..models import BrokerEvent, BrokerTimeout, OrderReport

PAPER_HOSTS = {"alpaca": frozenset({"paper-api.alpaca.markets", "data.alpaca.markets"}), "binance": frozenset({"testnet.binance.vision"}),
               "oanda": frozenset({"api-fxpractice.oanda.com"})}
LIVE_HOSTS = {"alpaca": frozenset({"api.alpaca.markets", "data.alpaca.markets"}), "binance": frozenset({"api.binance.com"}), "oanda": frozenset({"api-fxtrade.oanda.com"})}
# Public market data without credentials. Requests to these hosts must carry no key.
PUBLIC_DATA_HOSTS = {"binance": frozenset({"data-api.binance.vision"})}
TIMEOUT = (5, 15)


class EndpointRefused(RuntimeError):
    """A request was about to leave for a host that this mode does not allow."""


class MissingCredentials(RuntimeError):
    pass


class CredentialMismatch(RuntimeError):
    pass


class Redactor:
    """Removes known secrets from any text before it is stored, logged or shown."""

    def __init__(self, *secrets: str | None):
        self.secrets = sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True)

    def __call__(self, text: Any) -> str:
        t = str(text)
        for s in self.secrets:
            t = t.replace(s, "[redacted]")
        return t


class GuardedTransport(HTTPAdapter):
    """requests transport that checks the host first and always applies a timeout."""

    def __init__(self, allowed: frozenset[str], inner: Any = None):
        super().__init__(max_retries=0)
        self.allowed, self.inner = allowed, inner

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):       # noqa: D102
        u = urlsplit(request.url)
        if u.scheme != "https" or u.hostname not in self.allowed:
            raise EndpointRefused(f"{u.scheme}://{u.hostname} is not an allowed endpoint for this mode")
        target = self.inner or super()
        return target.send(request, stream=stream, timeout=timeout or TIMEOUT, verify=verify, cert=cert, proxies=proxies)


def guard(session: requests.Session, allowed: frozenset[str], inner: Any = None) -> requests.Session:
    session.adapters.clear()
    t = GuardedTransport(allowed, inner)
    session.mount("https://", t)
    session.mount("http://", t)
    session.max_redirects = 0
    return session


class ReadOnlyTransport(HTTPAdapter):
    """Lets GET through and refuses every other method before it leaves. Orders and cancels need POST, PUT or DELETE at every venue here."""

    def __init__(self, inner: HTTPAdapter):
        super().__init__(max_retries=0)
        self.inner = inner

    def send(self, request, **kw):                                         # noqa: D102
        if request.method != "GET":
            raise EndpointRefused(f"{request.method} is refused: this connection may only read")
        return self.inner.send(request, **kw)


def read_only(session: requests.Session) -> None:
    """Wrap a guarded session. The host allowlist below stays in force."""
    for prefix, t in list(session.adapters.items()):
        session.mount(prefix, ReadOnlyTransport(t))


T = TypeVar("T")


def complete(rep: OrderReport, filled: Decimal) -> OrderReport:
    """The venue's filled quantity and its list of executions must agree, otherwise the order stays uncertain for now."""
    have = sum((f.qty for f in rep.fills), Decimal(0))
    if have != filled:
        raise BrokerTimeout(f"the venue reports {filled} filled but lists executions for {have}")
    return rep


def read(fn: Callable[[], T], attempts: int = 3) -> T:
    """Repeat a read only request with growing pauses. Never used for orders."""
    for k in range(attempts):
        try:
            return fn()
        except BrokerTimeout:
            if k == attempts - 1:
                raise
            time.sleep(0.5 * 2 ** k)
    raise AssertionError


@dataclass
class Bar:
    open_ts: int
    close_ts: int
    open: str
    high: str
    low: str
    close: str
    volume: str = "0"
    bid_open: str | None = None
    ask_open: str | None = None
    bid_close: str | None = None
    ask_close: str | None = None


@dataclass
class AccountInfo:
    account_id: str
    currency: str
    cash: Decimal
    buying_power: Decimal
    trading_allowed: bool
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class CashActivity:
    ref: str
    kind: str                 # 'financing' or 'dividend'
    symbol: str
    amount_usd: Decimal
    ts: datetime
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class Eligibility:
    symbol: str
    ok: bool
    reason: str = ""


def quote_cost_fields(q: Any, price: Decimal, side: str) -> dict[str, Decimal]:
    """Split a real fill price into market reference, half spread and slippage, using the quote seen when the order was sent."""
    if q is None:
        return {}
    edge = q.ask if side == "BUY" else q.bid
    slip = (price - edge) if side == "BUY" else (edge - price)
    return {"mid": q.mid, "half_spread": abs(edge - q.mid), "slippage": slip}




def parse_ts(s: str) -> datetime:
    """RFC 3339 with any number of fractional digits, truncated to whole seconds."""
    from ..util import UTC
    head = s.rstrip("Z").split("+")[0].split(".")[0]
    return datetime.strptime(head, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)


class Venue:
    """Shared state of an adapter. Real venues never hold resting stops for us: the engine watches levels while it runs."""
    name = "venue"
    resting_stops = False

    def __init__(self, mode: str, redact: Redactor):
        self.mode, self.redact = mode, redact
        self.account = ""
        self.anchor: dict[str, str] = {}
        self._rules: dict[str, Any] = {}
        self._sent: dict[str, Any] = {}
        self.observed: dict[str, str] = {}          # raw venue order states seen, with the first time each was seen
        self.last_quote: dict[str, Any] = {}

    def rules(self, symbol: str) -> Any:
        return self._rules[symbol]

    def poll(self) -> list[BrokerEvent]:
        return []                                    # the paper runner asks for each open order instead

    def saw(self, state: str, ts: datetime | None = None) -> None:
        from ..util import UTC, iso
        self.observed.setdefault(state, iso(ts or datetime.now(UTC)))

"""What the robot needs from a trading program. The simulator and the Horizon Lab adapter both provide exactly this."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

D = Decimal
CENT = D("0.01")

# order states shown to the owner
PENDING, PARTIAL, FILLED, REJECTED, UNKNOWN, EXPIRED = "PENDING", "PARTIAL", "FILLED", "REJECTED", "UNKNOWN", "EXPIRED"
OPEN_STATES = (PENDING, PARTIAL, UNKNOWN)


class LiveRefused(RuntimeError):
    """Live trading is disabled in this release, whatever the settings say."""


class Refused(RuntimeError):
    """The trading program does not accept this order now. The text is shown to the owner."""


def usd(x: Decimal, sign: bool = False) -> str:
    q = x.quantize(CENT)
    q = abs(q) if q == 0 else q
    return f"{'-' if q < 0 else '+' if sign and q > 0 else ''}${abs(q):,.2f}"


def num(x: Decimal, places: int = 6) -> str:
    """A quantity or a price without trailing zeros and never in scientific notation."""
    s = f"{x.quantize(D(1).scaleb(-places)) if -x.as_tuple().exponent > places else x:f}"
    return (s.rstrip("0").rstrip(".") or "0") if "." in s else s


def money(x: Decimal) -> str:
    """A price with at least two places, and no more than two from 100 up."""
    s = num(x, 2 if x >= 100 else 5)
    whole, _, part = s.partition(".")
    return f"{whole}.{part:0<2}"


@dataclass(frozen=True)
class Plan:
    """One of the three holding plans. Without an offer it says why there is none."""
    horizon: str
    symbol: str = ""
    ready: bool = False
    headline: str = ""
    lines: tuple[str, ...] = ()
    ref: Any = None


@dataclass(frozen=True)
class Offer:
    """One exact order. The owner approves these values or nothing."""
    side: str
    symbol: str
    qty: Decimal
    type: str
    price: Decimal
    fee: Decimal
    total: Decimal
    opens: bool                 # True for a new entry, False when it only reduces a position
    horizon: str
    ref: Any = None
    simulated: bool = True


@dataclass(frozen=True)
class OrderView:
    intent: str
    state: str
    side: str
    symbol: str
    qty: Decimal
    filled: Decimal = D(0)
    price: Decimal = D(0)
    fee: Decimal = D(0)
    reason: str = ""
    opens: bool = True


@dataclass(frozen=True)
class Holding:
    symbol: str
    horizon: str                # the original category. An extension never changes it
    qty: Decimal
    entry: Decimal
    estimate: Decimal           # result after all fees if it were sold now: an estimate, not a realized result
    due: str
    first_due: str
    extended: bool = False
    why: str = ""
    ref: Any = None
    advice: str = ""            # HOLD or SELL, from a desk that gives advice


@dataclass(frozen=True)
class Closed:
    """A finished trade. How the price moved and what the owner got are separate facts."""
    symbol: str
    horizon: str
    direction: int
    bought: Decimal             # average entry price
    sold: Decimal               # average exit price
    fees: Decimal
    net: Decimal                # realized, after fees
    cash: Decimal               # money of this allocation afterwards
    reason: str = ""
    extended: str = ""


@dataclass
class Events:
    orders: list[OrderView] = field(default_factory=list)
    closed: list[Closed] = field(default_factory=list)


class Desk(Protocol):
    mode: str                   # "PAPER". The bridge refuses anything else
    name: str
    note: str

    def plans(self) -> list[Plan]: ...
    def ready(self) -> list[Plan]: ...              # in the trading program's own order of priority
    def offer(self, plan: Plan) -> Offer: ...
    def exit_offer(self, holding: Holding) -> Offer | None: ...
    def current(self, offer: Offer) -> bool: ...
    def submit(self, intent: str, offer: Offer) -> None: ...
    def find(self, intent: str) -> OrderView | None: ...
    def reconcile(self) -> bool: ...
    def set_paused(self, paused: bool, why: str) -> None: ...
    def fresh(self) -> bool: ...
    def holdings(self) -> list[Holding]: ...
    def cash(self) -> list[tuple[str, Decimal]]: ...
    def tick(self) -> Events: ...
    def close(self) -> None: ...

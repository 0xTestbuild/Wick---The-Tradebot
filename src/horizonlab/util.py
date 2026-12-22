"""Money, time and serialisation helpers. Money and quantities are always Decimal."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, getcontext
from functools import lru_cache
from typing import Any

getcontext().prec = 34
UTC = timezone.utc
D0 = Decimal(0)
D1 = Decimal(1)
CENT = Decimal("0.01")
MONEY_QUANTUM = Decimal("0.00000001")  # internal ledger precision, 1e-8 of a currency unit


def D(x: Any) -> Decimal:
    """Convert to Decimal. Floats go through repr so 0.1 stays 0.1."""
    if isinstance(x, Decimal):
        return x
    if hasattr(x, "item"):  # numpy scalar, checked first because np.float64 is a float with a different repr
        x = x.item()
    if isinstance(x, float):
        return Decimal(repr(x))
    return Decimal(x)


def money(x: Decimal) -> Decimal:
    return x.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_EVEN)


def floor_step(x: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return x
    return (x / step).to_integral_value(rounding=ROUND_FLOOR) * step


def ceil_step(x: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return x
    return (x / step).to_integral_value(rounding=ROUND_CEILING) * step


def ds(x: Decimal | None) -> str | None:
    """Canonical plain string of a Decimal (no exponent, no trailing zeros)."""
    if x is None:
        return None
    if x == 0:
        return "0"
    s = format(x, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def truncate(x: Decimal, places: int) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_DOWN)


# --- time -----------------------------------------------------------------
def utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=UTC)


@lru_cache(maxsize=200_000)
def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@lru_cache(maxsize=200_000)
def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def epoch(ts: datetime) -> int:
    return int(ts.timestamp())


@lru_cache(maxsize=400_000)
def from_epoch(s: int) -> datetime:
    return datetime.fromtimestamp(s, tz=UTC)


def add_months(d: date, n: int) -> date:
    """Calendar month arithmetic. Month ends and leap days clip to the last valid date."""
    idx = d.year * 12 + (d.month - 1) + n
    y, m = divmod(idx, 12)
    m += 1
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    last = (nxt - timedelta(days=1)).day
    return date(y, m, min(d.day, last))


# --- serialisation --------------------------------------------------------
def _default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return ds(o)
    if isinstance(o, datetime):
        return iso(o)
    if isinstance(o, date):
        return o.isoformat()
    if hasattr(o, "model_dump"):
        return o.model_dump()
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    raise TypeError(f"not serialisable: {type(o)}")


def dumps(o: Any) -> str:
    return json.dumps(o, default=_default, sort_keys=True, separators=(",", ":"))


def digest(o: Any, n: int = 16) -> str:
    raw = o if isinstance(o, bytes) else dumps(o).encode()
    return hashlib.sha256(raw).hexdigest()[:n]

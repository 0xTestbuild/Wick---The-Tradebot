"""Plain language helpers. Every sentence carries its evidence class, the facts it states and the records it rests on."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from ..util import D, D0, parse_iso

RECORDED, ESTIMATE, HYPOTHETICAL, PENDING = "RECORDED", "ESTIMATE", "HYPOTHETICAL", "PENDING"
BASIS_HELP = {
    RECORDED: "Taken from the ledger or another stored record.",
    ESTIMATE: "Calculated by the bot before the outcome was known, or a value that depends on an assumed sale.",
    HYPOTHETICAL: "Something that did not happen: a benchmark, or the choice that was not taken.",
    PENDING: "The date it depends on has not been reached."}
CENT = Decimal("0.01")
WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()


@dataclass(frozen=True)
class Sentence:
    text: str
    basis: str = RECORDED
    refs: tuple[tuple[str, str], ...] = ()              # (kind of record, record id)
    facts: dict[str, Any] = field(default_factory=dict)  # the numbers behind the words
    code: str = ""


def usd(x: Any, signed: bool = False) -> str:
    """Dollars and cents. An amount below half a cent keeps two significant digits instead of showing a false zero."""
    v = D(x)
    q = v.quantize(CENT, ROUND_HALF_EVEN)
    if q == 0 and v != 0:
        a = abs(v)
        places = min(8, -a.adjusted() + 1)
        s = f"{a:.{places}f}"
        if D(s) == 0:
            s = f"{a:.8f}"
        return ("-" if v < 0 else "+" if signed else "") + "$" + s
    return ("-" if q < 0 else "+" if signed and q > 0 else "") + f"${abs(q):,.2f}"


def alloc(x: Any) -> str:
    """An allocation: $10, not $10.00."""
    v = D(x)
    return f"${v:,.0f}" if v == v.to_integral_value() else usd(v)


def exact(x: Any) -> str:
    v = D(x).normalize()
    return ("-" if v < 0 else "") + f"${abs(v):,f}"


def amount(x: Any) -> str:
    """The size of a gain or cost in words: six cents, $0.42."""
    v = abs(D(x))
    q = v.quantize(CENT, ROUND_HALF_EVEN)
    c = int(q * 100)
    if q == 0:
        return usd(v)
    return "one cent" if c == 1 else f"{WORDS[c]} cents" if c <= 20 and q == v.quantize(Decimal("0.0001")) else usd(v)


def result(x: Any) -> str:
    v = D(x)
    return f"gained {usd(v)}" if v > 0 else f"lost {usd(-v)}" if v < 0 else "neither gained nor lost money"


def count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def pct(x: Any, places: int = 2, signed: bool = False) -> str:
    v = float(x)
    if v and round(abs(v), places) == 0:
        return f"{'-' if v < 0 else '+' if signed else ''}{abs(v):.2g}%"
    return f"{v:{'+' if signed else ''}.{places}f}%"


def price(x: Any) -> str:
    if x is None:
        return "n/a"
    v = D(x)
    a = abs(v)
    return f"{v:,.2f}" if a >= 1000 else f"{v:.3f}" if a >= 20 else f"{v:.5f}"


DISPLAY = {"tz": "America/Santo_Domingo"}          # changed once at start from the DISPLAY_TIMEZONE setting


def when(ts: str | datetime | None, tz: str | None = None, venue: str | None = None) -> str:
    """Local display time, with the venue's own time beside it when it matters (deadlines)."""
    if ts is None:
        return "not set"
    tz = tz or DISPLAY["tz"]
    t = parse_iso(ts) if isinstance(ts, str) else ts
    a = t.astimezone(ZoneInfo(tz))
    s = f"{a:%Y-%m-%d %H:%M} {short_tz(tz)}"
    if venue and venue != tz:
        b = t.astimezone(ZoneInfo(venue))
        s += f" ({b:%H:%M} {short_tz(venue)})" if b.date() == a.date() else f" ({b:%Y-%m-%d %H:%M} {short_tz(venue)})"
    return s


def short_tz(tz: str) -> str:
    return {"America/Santo_Domingo": "Santo Domingo", "America/New_York": "New York"}.get(tz, tz.rsplit("/", 1)[-1].replace("_", " "))


def day(ts: str | None) -> str:
    return ts[:10] if ts else "not set"


def duration(days: float) -> str:
    if days < 1:
        h = days * 24
        return f"{h * 60:.0f} minutes" if h < 1 else f"{h:.0f} hours" if round(h) != 1 else "1 hour"
    return f"{days:.0f} days" if round(days) != 1 else "1 day"


def join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


_ = D0

"""Wick Plus: 90 days with every robot, longer with a code from the store. It adds the second opinion of
Wick's own AI, more alerts, and reports.

A code is signed by the seller, and the app checks it without asking anybody. The days start when the owner enters the code. The same code
is the sign-in at Wick's AI, see opinion.py and wick/ai. It holds a number and the days, nothing about the owner.
Wick Plus never decides about a trade: without it the bot follows the same rules, limits and stops.
"""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from .desk import Refused

PUBLIC = bytes.fromhex("561b3bd861360627d86e4621ed00b527803ffaff638b26c8eafe71bd8c96608e")
DAYS = (31, 90, 366)                # one month, the days that come with a robot, one year
HEAD, WARN = "WICK-PLUS-", 7

# Ed25519 (RFC 8032), only the check. A phone has no library for it, and nothing here is secret.
P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
E_D = -121665 * pow(121666, P - 2, P) % P
_ROOT = pow(2, (P - 1) // 4, P)


def _x(y: int, odd: int) -> int | None:
    if y >= P:
        return None
    xx = (y * y - 1) * pow(E_D * y * y + 1, P - 2, P) % P
    x = pow(xx, (P + 3) // 8, P)
    if (x * x - xx) % P:
        x = x * _ROOT % P
    if (x * x - xx) % P or (x == 0 and odd):
        return None
    return P - x if x & 1 != odd else x


def _point(b: bytes) -> tuple[int, int, int, int] | None:
    n = int.from_bytes(b, "little")
    y = n & (1 << 255) - 1
    x = _x(y, n >> 255)
    return None if x is None else (x, y, 1, x * y % P)


def _add(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[int, int, int, int]:
    m, n = (a[1] - a[0]) * (b[1] - b[0]) % P, (a[1] + a[0]) * (b[1] + b[0]) % P
    c, d = 2 * a[3] * b[3] * E_D % P, 2 * a[2] * b[2] % P
    e, f, g, h = n - m, d - c, d + c, n + m
    return e * f % P, g * h % P, f * g % P, e * h % P


def _times(n: int, p: tuple[int, ...]) -> tuple[int, ...]:
    out: tuple[int, ...] = (0, 1, 1, 0)
    while n:
        if n & 1:
            out = _add(out, p)
        p = _add(p, p)
        n >>= 1
    return out


BASE = _point((4 * pow(5, P - 2, P) % P).to_bytes(32, "little"))


def signed(public: bytes, text: bytes, seal: bytes) -> bool:
    a, r, s = _point(public), _point(seal[:32]), int.from_bytes(seal[32:], "little")
    if len(seal) != 64 or a is None or r is None or s >= L:
        return False
    h = int.from_bytes(hashlib.sha512(seal[:32] + public + text).digest(), "little") % L
    x, y = _times(s, BASE), _add(r, _times(h, a))
    return (x[0] * y[2] - y[0] * x[2]) % P == 0 and (x[1] * y[2] - y[1] * x[2]) % P == 0


def read(code: str, public: bytes | None = None) -> tuple[str, int]:
    """The code's number and its days. Spaces and line breaks from an email do no harm."""
    t = "".join(code.split())
    try:
        raw = base64.b64decode(t[len(HEAD):].encode(), altchars=b"-_", validate=True) if t.upper().startswith(HEAD) else b""
    except ValueError:
        raw = b""
    if len(raw) != 75:                                  # 1 version, 2 days, 8 number, 64 seal
        raise Refused("That is not a whole Wick Plus code. Copy all of it, from WICK-PLUS to the end")
    days = int.from_bytes(raw[1:3], "big")
    if raw[0] != 1 or days not in DAYS or not signed(public or PUBLIC, b"wick plus" + raw[:11], raw[11:]):
        raise Refused("This Wick Plus code is not valid. Copy it again, or write to the store")
    return raw[3:11].hex(), days


def end(codes: list[dict[str, Any]]) -> datetime | None:
    """Every code starts when it was entered, or when the one before it ends."""
    t = None
    for c in codes:
        at = datetime.fromisoformat(c["at"])
        t = (at if t is None or at > t else t) + timedelta(days=c["days"])
    return t


class Plus:
    """What the owner has entered. It lives in the settings: a code opens no account and no money."""

    def __init__(self, settings: Any, now: Any = lambda: datetime.now(timezone.utc)):
        self.settings, self.now = settings, now

    @property
    def codes(self) -> list[dict[str, Any]]:
        """Only codes that are really signed count, whatever the file says."""
        out = []
        for c in self.settings.v.get("plus", []):
            key = (str(c.get("code")), str(c.get("at"))) if isinstance(c, dict) else ("", "")
            if key not in _KNOWN:
                try:
                    n, days = read(key[0])
                    at = datetime.fromisoformat(key[1])
                    _KNOWN[key] = {"code": key[0], "at": key[1], "number": n, "days": days} if at.tzinfo else None
                except (Refused, ValueError):
                    _KNOWN[key] = None
            if _KNOWN[key]:
                out.append(_KNOWN[key])
        return out

    @property
    def until(self) -> datetime | None:
        return end(self.codes)

    @property
    def on(self) -> bool:
        t = self.until
        return t is not None and self.now() < t

    @property
    def left(self) -> int:
        """Days, with a started one counted as a whole."""
        return max(0, -((self.now() - t) // timedelta(days=1))) if (t := self.until) else 0

    def add(self, code: str) -> str:
        code = "".join(code.split())
        n, days = read(code)
        have = self.codes
        if any(c["number"] == n for c in have):
            raise Refused("This code is already in use here")
        self.settings.save("plus", [{"code": c["code"], "at": c["at"]} for c in have] + [{"code": code, "at": self.now().isoformat(timespec="seconds")}])
        return f"Wick Plus is on until {self.until:%B} {self.until.day}, {self.until.year}."


_KNOWN: dict[tuple[str, str], dict[str, Any] | None] = {}

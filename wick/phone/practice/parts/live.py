"""This edition has pretend money only. There is no broker, no exchange and no real account in it."""
from __future__ import annotations

from typing import Any

MAX_ORDER = MAX_DAY = MAX_TOTAL = 0


class AtPlatform:
    """No account of this kind exists here."""


class Live:
    @staticmethod
    def remembered(home: Any) -> None:
        return None


def proven(root: Any, key: str) -> bool:
    return False


def allow(broker: Any) -> None:
    from .desk import LiveRefused
    raise LiveRefused("This edition has pretend money only")


def named_right(desk: Any) -> bool:
    return desk.mode == "PAPER"

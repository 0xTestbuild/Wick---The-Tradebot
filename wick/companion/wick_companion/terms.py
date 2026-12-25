"""The Terms of Use inside the app. The text is web/terms.js, the same as on the store's page for legal terms.

A new version gets a new number in both files. Then the app shows it and asks again, and until then it opens no new trades. Stops, exits
and the owner's own sales never wait for it.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

VERSION = "1.1"


def agreed(settings: Any) -> bool:
    return settings.v.get("terms", {}).get("version") == VERSION


def agree(settings: Any, m: dict[str, Any], now: datetime) -> None:
    if m.get("version") != VERSION or m.get("yes") is not True:
        raise ValueError("Tick the box first")
    settings.save("terms", {"version": VERSION, "at": now.isoformat(timespec="seconds")})

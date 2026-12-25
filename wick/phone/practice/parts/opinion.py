"""No second opinion in this edition: nothing about the owner or the market is sent to an AI."""
from __future__ import annotations

from typing import Any


class Opinions:
    wanted, why_not = False, "Not in this edition"

    def __init__(self, app: Any):
        pass

    def of(self, desk: Any, symbol: str) -> None:
        return None

    def check(self) -> None:
        pass

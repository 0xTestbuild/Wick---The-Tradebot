"""This edition keeps no key, because nothing can be connected."""
from __future__ import annotations

from typing import Any

DATA = ""
STORE: Any = None


class NoStore(RuntimeError):
    pass


def load(name: str) -> None:
    return None

"""Notifications come from the phone itself, see phone.py. Nothing leaves the phone."""
from __future__ import annotations

from collections.abc import Callable


def aside(work: Callable[[], object]) -> None:
    work()


def desktop(title: str, text: str) -> bool:
    return False


def phone(where: str, title: str, text: str) -> bool:
    return False

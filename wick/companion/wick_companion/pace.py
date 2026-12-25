"""The time that also counts while the device sleeps, and the switch that lets a phone rest between two looks at the market."""
from __future__ import annotations

import threading
import time

_ASLEEP_TOO = next((getattr(time, n) for n in ("CLOCK_BOOTTIME",) if hasattr(time, n)), None)
if _ASLEEP_TOO is None and hasattr(time, "clock_gettime") and hasattr(time, "CLOCK_MONOTONIC"):
    _ASLEEP_TOO = time.CLOCK_MONOTONIC          # on a Mac and an iPhone this one goes on during sleep, time.monotonic() does not


def now() -> float:
    """Seconds that only go forward. After a night's sleep everything that was due is due at once."""
    return time.clock_gettime(_ASLEEP_TOO) if _ASLEEP_TOO is not None else time.monotonic()


AWAKE = threading.Event()                       # cleared only by the phone app, see phone.py
AWAKE.set()


def wait(end: threading.Event) -> None:
    """Hold here while the app rests."""
    while not AWAKE.wait(1) and not end.is_set():
        pass

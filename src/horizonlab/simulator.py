"""A practice market for the control page: invented prices, the real engine, and time that runs fast.

One step is one half hour. Time stands still while a trade waits for the owner's answer, so there is time to read it.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from .config import CostConfig, Mode, RunConfig
from .control import Control
from .data.synthetic import generate
from .db import Store
from .runner import build_engine, dataset_manifest, make_book
from .util import epoch, from_epoch, utc

SYMBOLS = ("BTC/USDT", "ETH/USDT", "SOL/USDT", "EUR_USD")
HISTORY, START, END = utc(2023, 1, 1), utc(2025, 1, 1, 12), utc(2025, 4, 1, 12)


class Simulator:
    def __init__(self, path: Path | str, *, seed: int = 11, symbols: tuple[str, ...] = SYMBOLS, history: datetime = HISTORY, start: datetime = START, end: datetime = END, **control: Any):
        cfg = RunConfig(label="Practice market with invented prices, $10 per instrument", mode=Mode.OFFLINE, symbols=symbols, synthetic=True, seed=seed, costs=CostConfig(partial_fill_every=6))
        data = {s: generate(s, history, end + timedelta(days=1), seed) for s in symbols}
        book = make_book("practice-book", data, cfg, history, end, kind="synthetic replay")
        self.store = Store(path, Mode.OFFLINE.value, fast=True)
        book.persist(self.store, start, dataset_manifest(data), since=start)
        self.eng = build_engine(self.store, cfg, "practice", data, book, start, end)
        self.control = Control(self.eng, **control)
        self.end, self._times = end, self._clock(start, end)
        self.done = False

    def _clock(self, start: datetime, end: datetime) -> Iterator[int]:
        a, b, eng = epoch(start), epoch(end), self.eng
        ts = [x[(x > a) & (x <= b)] for d in eng.data.values() for x in (d.op, d.cl)]
        ts += [np.array([e[0] for e in eng._schedule], dtype=np.int64), np.arange((a // 86400 + 1) * 86400, b + 1, 86400, dtype=np.int64)]
        return iter(np.unique(np.concatenate(ts)).tolist())

    def step(self) -> bool:
        """Half an hour further. False while a preview waits, and at the end of the practice market."""
        c, eng = self.control, self.eng
        with c.lock:
            if c.previews and not c.auto or c.stop_requested or self.done:
                return False
            te = next(self._times, None)
            if te is None:
                self.done = True
                return False
            closes = [(s, d.pos_close[te]) for s, d in eng.data.items() if te in d.pos_close]
            opens = [(s, d.pos_open[te]) for s, d in eng.data.items() if te in d.pos_open]
            with self.store.tx():
                eng.step(from_epoch(te), closes, opens)
            c.expire()
            return True

    def state(self) -> dict[str, Any]:
        return self.control.state() | {"practice": True, "finished": self.done}

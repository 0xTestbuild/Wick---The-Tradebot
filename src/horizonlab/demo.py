"""Offline demo: a seeded synthetic market, every profile, paired policies, benchmarks and the named scenarios.

No network, credentials or paid services. Results are invented data and are labelled synthetic everywhere.
"""
from __future__ import annotations

import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .config import DEFAULT_HORIZONS, INSTRUMENTS, INTRADAY_SHORT, Category, CostConfig, ExtensionConfig, Mode, ProfileName, RunConfig
from .data.synthetic import generate
from .db import Store
from .market import InstrumentData
from .runner import dataset_manifest, make_book, replay
from .scenarios import SCENARIOS, run_scenario
from .util import utc

HISTORY, START, END = utc(2020, 1, 1), utc(2025, 1, 1, 12), utc(2026, 3, 31, 21, 30)
SEED = 13   # chosen because it exercises every category, exit type and an open yearly position, not for its result
SYMBOLS = tuple(INSTRUMENTS)


def demo_data(seed: int = SEED, symbols: tuple[str, ...] = SYMBOLS, history: datetime = HISTORY, end: datetime = END) -> dict[str, InstrumentData]:
    from datetime import timedelta
    return {s: generate(s, history, end + timedelta(days=1), seed) for s in symbols}


def demo_configs() -> dict[str, RunConfig]:
    base = dict(mode=Mode.OFFLINE, symbols=SYMBOLS, synthetic=True, seed=SEED, costs=CostConfig(partial_fill_every=6))
    fixed = ExtensionConfig(policy="fixed")
    comp = dict(is_comparison=True)
    return {
        "demo-per-instrument": RunConfig(label="Demo: $10 per instrument, automatic extensions", **base),
        "demo-per-instrument-fixed": RunConfig(label="Demo: $10 per instrument, always exit on schedule", extension=fixed, **base, **comp),
        "demo-per-instrument-always": RunConfig(label="Demo: $10 per instrument, extend every eligible loser (research)", extension=ExtensionConfig(policy="always"), **base, **comp),
        "demo-per-instrument-anypnl": RunConfig(label="Demo: $10 per instrument, forward test for winners and losers", extension=ExtensionConfig(policy="dynamic_any_pnl"), **base, **comp),
        "demo-per-instrument-cash": RunConfig(label="Demo: cash benchmark, per instrument", benchmark="cash", **base, **comp),
        "demo-per-instrument-passive": RunConfig(label="Demo: buy and hold benchmark, per instrument", benchmark="passive", **base, **comp),
        "demo-per-instrument-intraday": RunConfig(label="Demo: intraday preset, flat before the session ends", categories=(Category.SHORT,),
                                                  horizons=DEFAULT_HORIZONS | {Category.SHORT: INTRADAY_SHORT}, entry_gate=False, **base, **comp),
        "demo-per-instrument-ungated": RunConfig(label="Demo: $10 per instrument without the cost gate (research)", entry_gate=False, **base, **comp),
        "demo-three-markets": RunConfig(label="Demo: $10 shared per market", profile=ProfileName.THREE_MARKETS, **base),
        "demo-three-markets-cash": RunConfig(label="Demo: cash benchmark, shared per market", profile=ProfileName.THREE_MARKETS, benchmark="cash", **base, **comp),
        "demo-three-markets-passive": RunConfig(label="Demo: buy and hold benchmark, shared per market", profile=ProfileName.THREE_MARKETS, benchmark="passive", **base, **comp),
        "demo-scaled-x100": RunConfig(label="Demo: $10 per instrument scaled 100 times", multiplier=Decimal(100), **base),
        "demo-scaled-x100-passive": RunConfig(label="Demo: buy and hold benchmark, scaled 100 times", multiplier=Decimal(100), benchmark="passive", **base, **comp),
    }


def build_demo(path: Path, *, only: tuple[str, ...] | None = None, log=print) -> Path:
    """Write a complete demo database. An existing demo file is replaced only when the new one is ready."""
    t0 = time.time()
    tmp = Path(path).with_suffix(".building")
    for p in (tmp, Path(f"{tmp}-wal"), Path(f"{tmp}-shm")):
        p.unlink(missing_ok=True)
    store = Store(tmp, Mode.OFFLINE.value, fast=True)
    data = demo_data()
    log(f"synthetic market ready: {sum(len(d) for d in data.values()):,} bars ({time.time() - t0:.1f}s)")
    cfgs = demo_configs()
    book = make_book("demo-book", data, next(iter(cfgs.values())), HISTORY, END, kind="synthetic replay")
    book.persist(store, START, dataset_manifest(data), since=START)
    log(f"forecast book ready: {len(book.items):,} opportunities ({time.time() - t0:.1f}s)")
    for rid, cfg in cfgs.items():
        if only and rid not in only:
            continue
        eng = replay(store, cfg, rid, data, book, START, END, experiment="demo")
        log(f"{rid}: {len(eng.trades)} trades ({time.time() - t0:.1f}s)")
    for name in SCENARIOS:
        run_scenario(store, name)
    log(f"{len(SCENARIOS)} named scenarios ready ({time.time() - t0:.1f}s)")
    store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    store.conn.execute("PRAGMA journal_mode=DELETE")
    store.close()
    for suffix in ("-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    tmp.replace(path)
    return Path(path)

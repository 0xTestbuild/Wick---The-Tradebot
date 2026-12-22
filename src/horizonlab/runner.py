"""Builds replay runs. One forecast book is shared by every run on the same data, because forecasts do not depend on positions."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from .clock import VirtualClock
from .config import RunConfig
from .costs import offline_rules
from .db import Store
from .engine import Engine, ReplayMarket, register_run
from .forecasting import ForecastBook, Forecaster
from .market import InstrumentData
from .simbroker import SimBroker


# Modules that can change a decision, a fill, a balance or a metric. Adapters, reports and the dashboard cannot.
CORE = ("calendars", "clock", "config", "costs", "engine", "extension", "forecasting", "horizons", "ledger", "market", "models", "orders", "risk", "simbroker",
        "strategies", "util", "data/binance_archive", "data/cache", "data/loaders", "data/synthetic", "research/metrics", "research/study")


@lru_cache(maxsize=1)
def code_fingerprint() -> str:
    """Hash of the source that determines results. Stored with every run in place of a version control revision."""
    h, root = hashlib.sha256(), Path(__file__).parent
    for name in CORE:
        h.update(name.encode())
        h.update((root / f"{name}.py").read_bytes())
    return h.hexdigest()[:16]


def dataset_manifest(data: dict[str, InstrumentData]) -> dict[str, Any]:
    from .util import from_epoch, iso
    return {s: {"source": d.source, "synthetic": d.synthetic, "access": d.access, "bars": len(d), "fingerprint": d.fingerprint, "duplicates_dropped": d.duplicates,
                "first": iso(from_epoch(int(d.cl[0]))), "last": iso(from_epoch(int(d.cl[-1]))), "corporate_actions": len(d.actions)} for s, d in data.items()}


ASSUMPTIONS = {
    "usd_to_usdt": "Synthetic conversion at 1 USD per USDT with zero cost unless the run configuration says otherwise.",
    "spread_and_slippage": "Simulated from the venue rules of the run. No historical bid and ask is available for trade price bars.",
    "stop_and_target_in_one_bar": "The stop is assumed to come first.",
    "idle_cash": "Earns no interest.", "live_orders": "None. All fills in this run are simulated.",
}


@dataclass
class Replay:
    engine: Engine
    store: Store
    run_id: str
    book: ForecastBook
    extra: dict[str, Any] = field(default_factory=dict)


def build_engine(store: Store, cfg: RunConfig, run_id: str, data: dict[str, InstrumentData], book: ForecastBook, start: datetime, end: datetime, *,
                 experiment: str | None = None, extra_rates: dict[str, tuple[Decimal, str]] | None = None, unavailable: dict[str, str] | None = None) -> Engine:
    """Create or resume a replay run. Resuming rebuilds state from the database and the open orders from the order table."""
    data = {s: data[s] for s in cfg.symbols if s in data}
    rules = {s: offline_rules(s, cfg.costs) for s in data}
    fresh = store.one("SELECT 1 FROM runs WHERE run_id=?", (run_id,)) is None
    if fresh:
        man = dataset_manifest(data) | {s: {"source": None, "unavailable": why, "bars": 0} for s, why in (unavailable or {}).items()}
        register_run(store, cfg, run_id, start, experiment=experiment, manifest=man, rules=rules, book_id=book.book_id, assumptions=ASSUMPTIONS, fingerprint=code_fingerprint())
    clock = VirtualClock(start)
    market = ReplayMarket(data, rules)
    market.start(start)
    broker = SimBroker(data, rules, cfg.costs, lambda: eng.asset_usd(), clock.now)
    eng = Engine(store, cfg, run_id, market, broker, book, clock, extra_rates=extra_rates, start=start, end=end)
    if not fresh:
        pos: dict[str, Decimal] = {}
        for lot in eng.ledger.lots.values():
            pos[lot.symbol] = pos.get(lot.symbol, Decimal(0)) + lot.qty
        broker.restore(list(eng.om.orders.values()), pos)
    return eng


def replay(store: Store, cfg: RunConfig, run_id: str, data: dict[str, InstrumentData], book: ForecastBook, start: datetime, end: datetime, **kw: Any) -> Engine:
    eng = build_engine(store, cfg, run_id, data, book, start, end, **kw)
    eng.run(start, end)
    eng.finish(end)
    return eng


def make_book(book_id: str, data: dict[str, InstrumentData], cfg: RunConfig, start: datetime, end: datetime, kind: str = "replay",
              forecasters: dict[str, Forecaster] | None = None) -> ForecastBook:
    return ForecastBook(book_id, data, cfg.forecast, kind, forecasters).build(start, end)

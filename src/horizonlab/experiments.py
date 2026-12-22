"""Headless replays and the paired policy comparison from a configuration file, on synthetic or genuine cached data."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from .config import ExtensionConfig, Mode, RunConfig
from .data.loaders import load_binance
from .data.synthetic import generate
from .db import Store
from .market import InstrumentData
from .runner import dataset_manifest, make_book, replay
from .util import D

POLICIES = ("dynamic", "fixed", "always", "dynamic_any_pnl")
WARMUP = timedelta(days=5 * 365)


def load(cfg: RunConfig, start: datetime, end: datetime, data_root: Path) -> tuple[dict[str, InstrumentData], dict[str, str]]:
    """Synthetic configurations get generated prices; all others only what is in the cache. A gap is reported, never filled."""
    if cfg.synthetic:
        return {s: generate(s, start - WARMUP, end + timedelta(days=1), cfg.seed) for s in cfg.symbols}, {}
    from .research.study import load_other
    data, missing = {}, {}
    for s in cfg.symbols:
        d, info = load_binance(data_root, s) if "/" in s else load_other(data_root, s) if s in ("SPY", "EUR_USD") else (None, {"reason": "no history provider is set up for this instrument"})
        if d is None:
            missing[s] = info["reason"]
        else:
            data[s] = d
    return data, missing


def run(cfg: RunConfig, run_id: str, start: datetime, end: datetime, db: Path, data_root: Path, variants: dict[str, RunConfig] | None = None, log=print) -> list[str]:
    """Replay one configuration, or several on the same data and forecasts."""
    cfgs = variants or {run_id: cfg}
    data, missing = load(cfg, start, end, data_root)
    for s, why in missing.items():
        log(f"{s}: no genuine data ({why}). It stays unavailable; nothing is generated in its place.")
    if not data:
        raise SystemExit("no data for any instrument of this configuration")
    st = Store(db, cfg.mode.value, fast=True)
    try:
        taken = [r[0] for r in st.all("SELECT run_id FROM runs") if r[0] in cfgs]
        if taken:
            raise SystemExit(f"run {', '.join(taken)} exists already in {db}. Runs are append only; choose another --run-id.")
        log(f"{sum(len(d) for d in data.values()):,} bars for {', '.join(data)}; building forecasts")
        first = start - WARMUP
        book = make_book(f"{run_id}-book", data, cfg, first, end, kind="synthetic replay" if cfg.synthetic else "replay")
        book.persist(st, start, dataset_manifest(data), since=start)
        for rid, c in cfgs.items():
            eng = replay(st, c, rid, data, book, start, end, experiment="headless", unavailable=missing)
            log(f"{rid}: {len(eng.trades)} trades, ${sum((eng.value(s)['equity'] for s in eng.ledger.sleeves), D(0)):.4f}")
    finally:
        st.close()
    return list(cfgs)


def policy_variants(cfg: RunConfig, run_id: str) -> dict[str, RunConfig]:
    """The same portfolio with extensions on and off, plus cash and buy and hold. Only the policy differs."""
    base = cfg.model_dump()
    out = {}
    for p in POLICIES:
        ext = ExtensionConfig.model_validate(base["extension"] | {"policy": p})
        out[f"{run_id}-{p.replace('_', '-')}"] = cfg.model_copy(update={"extension": ext, "label": f"{cfg.label}, policy {p}", "is_comparison": p != "dynamic", "benchmark": "none"})
    for b in ("cash", "passive"):
        out[f"{run_id}-{b}"] = cfg.model_copy(update={"benchmark": b, "label": f"{cfg.label}, {b} benchmark", "is_comparison": True})
    return out


def policy_table(db: Path, run_ids: list[str]) -> list[dict[str, Any]]:
    from .reporting.briefing import extension_totals
    from .reporting.read import Reader
    out = []
    for rid in run_ids:
        with Reader(db, rid) as r:
            x = extension_totals(r)
            closed = [t for t in r.real_trades if t.status == "CLOSED"]
            out.append({"run_id": rid, "policy": r.run["config"]["benchmark"] if r.run["config"]["benchmark"] != "none" else r.run["config"]["extension"]["policy"], "at": r.at, "equity": r.equity,
                        "net": r.equity - r.initial, "nlv": D(r.now["nlv_usd"]) if r.now else r.initial, "closed": len(closed), "won": sum(1 for t in closed if t.net > 0),
                        "open": sum(1 for t in r.real_trades if t.held), "open_losers": sum(1 for t in r.real_trades if t.held and (t.net_after_exit or 0) < 0),
                        "days": sum(t.held_days(r.at) for t in r.real_trades), "initial": r.initial, **x})
    return out


def mode_of(cfg: RunConfig) -> Mode:
    return Mode.OFFLINE if cfg.synthetic else Mode.REPLAY


_ = Decimal

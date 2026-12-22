"""Historical study with a freeze before evaluate protocol.

prepare   collect genuine data, record fingerprints, coverage and what is unavailable
develop   development and validation runs, ridge penalty selection on 2021-2022 only, every tried setting logged
freeze    write the frozen manifest and its hash
evaluate  run 2023-2025 once per frozen manifest; each access is logged; a changed input is refused
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from ..config import DEFAULT_HORIZONS, INTRADAY_SHORT, Category, CostConfig, ExtensionConfig, ForecastConfig, Mode, RiskConfig, RunConfig
from ..data.cache import ParquetCache, coverage
from ..data.loaders import load_binance
from ..db import Store
from ..forecasting import HORIZONS, ForecastBook, Forecaster
from ..market import InstrumentData
from ..runner import code_fingerprint, dataset_manifest, replay
from ..util import digest, dumps, iso, utc
from .metrics import block_bootstrap_sum, compute, equity_series, forecast_table

SPLITS = {"development": (utc(2016, 1, 1), utc(2020, 12, 31, 23, 59)), "validation": (utc(2021, 1, 1), utc(2022, 12, 31, 23, 59)),
          "evaluation": (utc(2023, 1, 1), utc(2025, 12, 31, 23, 59))}
ALPHA_GRID = (0.3, 1.0, 10.0)
SCALE = Decimal(100)
SHORT, MID, LONG = Category.SHORT, Category.MID, Category.LONG
SINGLE = [(SHORT, "ema_adx"), (SHORT, "rsi_bb_reversion"), (SHORT, "donchian_breakout"), (MID, "ema_adx"), (MID, "rsi_bb_reversion"), (MID, "donchian_breakout"),
          (LONG, "monthly_trend"), (LONG, "annual_rebalance")]
REQUIRED = {"SPY": "Alpaca historical stock bars need ALPACA_PAPER_KEY_ID and ALPACA_PAPER_SECRET_KEY",
            "EUR_USD": "OANDA candle history needs OANDA_PRACTICE_TOKEN", "BTC/USDT": "run: python -m horizonlab fetch-history"}


def variants(sensitivity: bool) -> dict[str, dict[str, Any]]:
    """Every run of a split. Declared before evaluation."""
    v: dict[str, dict[str, Any]] = {"cash": dict(benchmark="cash"), "passive": dict(benchmark="passive")}
    for c, s in SINGLE:
        base = dict(router=False, strategies=((c, s),), categories=(c,))
        if s == "annual_rebalance":
            base["long_preset"] = s
        v[f"{c.value}-{s}"] = base
        v[f"{c.value}-{s}-nogate"] = base | dict(entry_gate=False)
    for tag, g in (("router", {}), ("router-nogate", dict(entry_gate=False))):
        for pol in ("dynamic", "fixed", "always", "dynamic_any_pnl"):
            v[f"{tag}-{pol}"] = g | dict(extension=ExtensionConfig(policy=pol))
        for c in (SHORT, MID, LONG):
            v[f"{tag}-dynamic-only-{c.value}"] = g | dict(categories=(c,))
    v["router-dynamic-no-drawdown-halt"] = dict(risk=RiskConfig(drawdown_halt_enabled=False))
    v["router-nogate-dynamic-no-drawdown-halt"] = dict(entry_gate=False, risk=RiskConfig(drawdown_halt_enabled=False))
    v["router-nogate-fixed-no-drawdown-halt"] = dict(entry_gate=False, risk=RiskConfig(drawdown_halt_enabled=False), extension=ExtensionConfig(policy="fixed"))
    v["router-nogate-always-no-drawdown-halt"] = dict(entry_gate=False, risk=RiskConfig(drawdown_halt_enabled=False), extension=ExtensionConfig(policy="always"))
    v["intraday-preset-nogate"] = dict(categories=(SHORT,), horizons=DEFAULT_HORIZONS | {SHORT: INTRADAY_SHORT}, entry_gate=False)
    if sensitivity:
        two, three = Decimal(2), Decimal(3)
        for tag, g in (("router", {}), ("router-nogate", dict(entry_gate=False)), ("passive", dict(benchmark="passive"))):
            for n, cc in {"costs-x2": CostConfig(spread_mult=two, slippage_mult=two, fee_mult=two), "costs-x3": CostConfig(spread_mult=three, slippage_mult=three, fee_mult=three),
                          "delay-1bar": CostConfig(delay_bars=1), "zero-costs": CostConfig(spread_mult=Decimal(0), slippage_mult=Decimal(0), fee_mult=Decimal(0))}.items():
                v[f"{tag}~{n}"] = g | dict(costs=cc)
    return v


# --- worker processes load data once -----------------------------------------------------------------------------------
_W: dict[str, Any] = {}


def _init(root: str, symbol: str, alphas: dict[str, float]) -> None:
    d, _ = load_binance(Path(root), symbol) if symbol == "BTC/USDT" else load_other(Path(root), symbol)
    fc = ForecastConfig(alphas=alphas)
    _W.update(symbol=symbol, data={symbol: d}, fc=fc)
    _W["book"] = ForecastBook(f"study-{symbol.replace('/', '')}", _W["data"], fc, "replay").build(SPLITS["development"][0], SPLITS["evaluation"][1])


def load_other(root: Path, symbol: str) -> tuple[InstrumentData | None, dict]:
    src = {"SPY": "alpaca", "EUR_USD": "oanda"}[symbol]
    df = ParquetCache(root).load(src, symbol, "30m")
    if df is None:
        return None, {"reason": REQUIRED[symbol]}
    m = ParquetCache(root).manifest(src, symbol, "30m")
    from ..market import CorporateAction
    acts = tuple(CorporateAction(a["kind"], a["ex_date"], Decimal(a["amount"]), a.get("pay_date"), a.get("source", src)) for a in m.get("corporate_actions", []))
    return InstrumentData(symbol, df, acts, source=m.get("provider", src), synthetic=False, access=m.get("license", "")), {"rows": len(df)}


def make_config(symbol: str, name: str, kw: dict[str, Any], mult: Decimal, fc: ForecastConfig) -> RunConfig:
    return RunConfig(label=f"{symbol} {name} x{mult}", mode=Mode.REPLAY, symbols=(symbol,), multiplier=mult, synthetic=False, forecast=fc,
                     is_comparison=name != "router-dynamic", **kw)


def _one(job: tuple[str, str, dict[str, Any], str, str | None]) -> dict[str, Any]:
    split, name, kw, mult, db = job
    a, b = SPLITS[split]
    sym = _W["symbol"]
    d = _W["data"][sym]
    from ..util import from_epoch
    a = max(a, from_epoch(int(d.op[0])))
    cfg = make_config(sym, name, kw, Decimal(mult), _W["fc"])
    rid = f"{sym.replace('/', '')}-{split}-{name}-x{mult}"
    st = Store(db or ":memory:", Mode.REPLAY.value, fast=True)
    _W["book"].linked.clear()
    replay(st, cfg, rid, _W["data"], _W["book"], a, b, experiment=f"study-{split}")
    m = compute(st.conn, rid)
    ts, eq, nlv, _f = equity_series(st.conn, rid)
    rev = [dict(r) | {"detail": json.loads(r["detail"])} for r in st.all("SELECT * FROM extension_reviews WHERE run_id=?", (rid,))]
    out = {r["review_id"]: json.loads(r["detail"]) for r in st.all("SELECT * FROM extension_outcomes WHERE run_id=?", (rid,))}
    reviews = [{"trade_id": r["trade_id"], "category": r["category"], "regime": r["detail"].get("regime"), "outcome": r["outcome"], "code": r["reason_code"], "eligible": r["eligible"],
                "would": r["detail"].get("dynamic_policy_decision"), "at": r["known_at"], "incremental": r["detail"].get("incremental_usd"), "conservative": r["detail"].get("conservative_usd"),
                "uncertainty": r["detail"].get("uncertainty_usd"), "notional": r["detail"].get("notional_usd"), "scored": out.get(r["review_id"])} for r in rev]
    early = st.one("SELECT COUNT(*) FROM trade_events WHERE run_id=? AND event='EXIT_REQUESTED' AND payload LIKE '%\"early\":true%'", (rid,))[0]
    st.close()
    return {"split": split, "variant": name, "multiplier": mult, "symbol": sym, "metrics": m, "days": ts, "equity": eq.tolist(), "nlv": nlv.tolist(), "reviews": reviews, "early_exits": early}


def prepare(root: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"available": {}, "unavailable": {}}
    for sym in ("SPY", "BTC/USDT", "EUR_USD"):
        d, info = load_binance(root, sym) if sym == "BTC/USDT" else load_other(root, sym)
        if d is None:
            out["unavailable"][sym] = {"status": "UNVERIFIED", "reason": info["reason"], "horizons": ["SHORT", "MID", "LONG"]}
            continue
        cov = {k: coverage(sym, d.frame(), max(a, SPLITS["development"][0]) if k != "development" else _first(d), b) for k, (a, b) in SPLITS.items()}
        out["available"][sym] = dataset_manifest({sym: d})[sym] | {"coverage_30m": cov, "irregular_bars_excluded": info.get("irregular_bars_excluded", 0),
                                                                   "daily_bars": "aggregated from 30 minute bars per venue session", "monthly_bars": "aggregated from completed daily bars"}
    return out


def _first(d: InstrumentData) -> datetime:
    from ..util import from_epoch
    return from_epoch(int(d.op[0]))


def select_alphas(data: dict[str, InstrumentData]) -> dict[str, Any]:
    """Choose one ridge penalty per horizon on validation forecasts whose targets also mature inside validation."""
    a, b = SPLITS["validation"]
    tried, best = [], {}
    for alpha in ALPHA_GRID:
        fc = ForecastConfig(alphas={h: alpha for h in HORIZONS})
        book = ForecastBook("select", data, fc, "replay", {s: Forecaster(d, fc) for s, d in data.items()}).build(a, b)
        for r in forecast_table(book.items, iso(a), iso(b)):
            tried.append({"alpha": alpha, **{k: r.get(k) for k in ("symbol", "horizon", "scored", "nonoverlapping", "ridge_mae_pct", "zero_mae_pct")}})
    for h in HORIZONS:
        rows = [t for t in tried if t["horizon"] == h and t["ridge_mae_pct"] is not None]
        best[h] = min(rows, key=lambda t: (t["ridge_mae_pct"], -t["alpha"]))["alpha"] if rows else 1.0
    return {"grid": list(ALPHA_GRID), "criterion": "lowest mean absolute error on validation forecasts maturing inside validation; strongest penalty wins ties",
            "tried": tried, "selected": best, "purged": "forecasts issued in validation with a target after 2022-12-31 are excluded from selection"}


def _run_jobs(root: Path, symbol: str, alphas: dict[str, float], jobs: list[tuple], workers: int, log) -> list[dict[str, Any]]:
    t0 = time.time()
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(str(root), symbol, alphas)) as p:
        res = list(p.map(_one, jobs, chunksize=2))
    log(f"{symbol}: {len(jobs)} runs in {time.time() - t0:.0f}s")
    return res


def develop(root: Path, out: Path, workers: int = 4, log=print) -> dict[str, Any]:
    prep = prepare(root)
    data = {s: (load_binance(root, s) if s == "BTC/USDT" else load_other(root, s))[0] for s in prep["available"]}
    sel = select_alphas(data)
    res = []
    for sym in data:
        jobs = [(sp, n, kw, m, None) for sp in ("development", "validation") for n, kw in variants(False).items() for m in ("1", str(SCALE))]
        res += _run_jobs(root, sym, sel["selected"], jobs, workers, log)
    out.mkdir(parents=True, exist_ok=True)
    (out / "development.json").write_text(dumps({"data": prep, "selection": sel, "runs": res, "at": iso(datetime.now(UTC).replace(microsecond=0))}))
    return {"data": prep, "selection": sel, "runs": res}


VERSION = 2
REVISIONS = [
    {"version": 1, "manifest_sha256": "b8316bbb43b6025acfa3d0d5bc109fc97df52fafecacfdb035fff5d1a8a3235f", "code_fingerprint": "2154687fc8a16859", "status": "superseded",
     "kept_as": "config/study_manifest_v1.json"},
    {"version": 2, "status": "current", "why": "A consistency audit of the synthetic demo found that leftover quantity of a closed trade could be claimed by two resting stop orders and sold twice, "
     "and that a position below the venue minimum was not marked overdue. Both are accounting defects of the engine. Every parameter, threshold, model setting, data split and variant is the same as in version 1.",
     "effect_on_data_reservation": "The 2023 to 2025 period had already been evaluated once with version 1. No choice was changed because of those results, but this is a second look at the same period, not fresh data."}]


def manifest_body(prep: dict[str, Any], sel: dict[str, Any]) -> dict[str, Any]:
    base = RunConfig(label="study base", mode=Mode.REPLAY, symbols=("BTC/USDT",), synthetic=False, forecast=ForecastConfig(alphas=sel["selected"]))
    return {
        "study": "horizonlab reference historical study", "version": VERSION, "revisions": REVISIONS, "splits": {k: [iso(a), iso(b)] for k, (a, b) in SPLITS.items()},
        "bar_size": "30 minute bars; daily and monthly bars aggregated from them", "symbols_required": ["SPY", "BTC/USDT", "EUR_USD"], "data": prep,
        "benchmarks": {"cash": "$10 held in cash, zero interest", "passive": "buy at the first review with the full allocation, same fees, spread and slippage, never sell",
                       "FX passive": "long the base currency with the configured financing convention"},
        "extension_policy": base.extension.model_dump(mode="json"), "forecast": base.forecast.model_dump(mode="json"), "alpha_selection": {k: sel[k] for k in ("grid", "criterion", "selected", "purged")},
        "horizons": {k.value: v.model_dump(mode="json") for k, v in base.horizons.items()}, "strategy": {k.value: v.model_dump(mode="json") for k, v in base.strategy.items()},
        "risk": base.risk.model_dump(mode="json"), "costs": base.costs.model_dump(mode="json"), "variants": list(variants(True)), "multipliers": ["1", str(SCALE)],
        "drawdown_resets": "No manual reset is performed in the replay. Variants ending in no-drawdown-halt show the effect.",
        "bootstrap": {"method": "moving block", "block_days": 21, "reps": 2000, "seed": 7}, "retrieval": {"BTC/USDT": "python -m horizonlab fetch-history (Binance Vision, SHA-256 verified)"}}


def freeze(out: Path, manifest_path: Path) -> dict[str, Any]:
    dev = json.loads((out / "development.json").read_text())
    body = manifest_body(dev["data"], dev["selection"])
    m = {"body": body, "sha256": digest(body, 64), "frozen_at": iso(datetime.now(UTC).replace(microsecond=0)), "code_fingerprint_at_freeze": code_fingerprint()}
    manifest_path.write_text(json.dumps(m, indent=1, sort_keys=True))
    return m


PERSIST = ("cash", "passive", "router-dynamic", "router-fixed", "router-always", "router-nogate-dynamic", "router-nogate-fixed", "router-nogate-always", "router-nogate-dynamic_any_pnl")


def evaluate(root: Path, out: Path, manifest_path: Path, replay_db: Path | None = None, workers: int = 4, log=print) -> dict[str, Any]:
    if not manifest_path.exists():
        raise SystemExit("the study is not frozen yet; run: python -m horizonlab study develop, then study freeze")
    man = json.loads(manifest_path.read_text())
    if digest(man["body"], 64) != man["sha256"]:
        raise SystemExit("the frozen manifest was edited; version it and reserve new evaluation data")
    prep = prepare(root)
    for s, d in man["body"]["data"]["available"].items():
        if prep["available"].get(s, {}).get("fingerprint") != d["fingerprint"]:
            raise SystemExit(f"{s} data differ from the frozen fingerprint; this evaluation is refused")
    log_file = out / "evaluation_access_log.jsonl"
    out.mkdir(parents=True, exist_ok=True)
    with log_file.open("a") as f:
        f.write(json.dumps({"at": iso(datetime.now(UTC).replace(microsecond=0)), "manifest": man["sha256"], "code": code_fingerprint()}) + "\n")
    alphas, res, tables = man["body"]["forecast"]["alphas"], [], {}
    for sym in man["body"]["data"]["available"]:
        jobs = [("evaluation", n, kw, m, None) for n, kw in variants(True).items() for m in ("1", str(SCALE))]
        res += _run_jobs(root, sym, alphas, jobs, workers, log)
        _init(str(root), sym, alphas)
        a, b = SPLITS["evaluation"]
        tables[sym] = forecast_table([x for x in _W["book"].items], iso(a), iso(b))
        if replay_db is not None:
            tmp = replay_db.with_suffix(".building")
            tmp.unlink(missing_ok=True)
            st = Store(tmp, Mode.REPLAY.value, fast=True)
            _W["book"].persist(st, a, dataset_manifest(_W["data"]), since=a)
            st.close()
            for n in PERSIST:
                for mlt in ("1", str(SCALE)):
                    _one(("evaluation", n, variants(True)[n], mlt, str(tmp)))
            st = Store(tmp, Mode.REPLAY.value, fast=True)
            st.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            st.conn.execute("PRAGMA journal_mode=DELETE")
            st.close()
            tmp.replace(replay_db)
            log(f"replay database written: {replay_db}")
    result = {"manifest_sha256": man["sha256"], "unavailable": man["body"]["data"]["unavailable"], "runs": res, "forecasts": tables, "comparisons": comparisons(res),
              "extension": extension_summary(res), "at": iso(datetime.now(UTC).replace(microsecond=0)), "code_fingerprint": code_fingerprint()}
    (out / "evaluation.json").write_text(dumps(result))
    return result


def comparisons(res: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Paired daily dollar differences with block bootstrap intervals."""
    by = {(r["symbol"], r["split"], r["variant"], r["multiplier"]): r for r in res}
    pairs = [("router-dynamic", "cash"), ("router-dynamic", "passive"), ("router-dynamic", "router-fixed"), ("router-always", "router-fixed"), ("router-nogate-dynamic", "cash"),
             ("router-nogate-dynamic", "passive"), ("router-nogate-dynamic", "router-nogate-fixed"), ("router-nogate-always", "router-nogate-fixed"),
             ("router-nogate-dynamic_any_pnl", "router-nogate-fixed"), ("router-nogate-always-no-drawdown-halt", "router-nogate-fixed-no-drawdown-halt"),
             ("router-nogate-dynamic-no-drawdown-halt", "router-nogate-fixed-no-drawdown-halt")]
    out = []
    for (sym, sp, n, m) in list(by):
        for a, b in pairs:
            if n == a and (sym, sp, b, m) in by:
                x, y = np.array(by[(sym, sp, a, m)]["equity"]), np.array(by[(sym, sp, b, m)]["equity"])
                k = min(len(x), len(y))
                d = np.diff(x[:k] - y[:k], prepend=0.0)
                out.append({"symbol": sym, "split": sp, "a": a, "b": b, "multiplier": m, "difference_usd": float(x[k - 1] - y[k - 1]), "bootstrap": block_bootstrap_sum(d)})
    return out


def extension_summary(res: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Paired per decision results by policy run, category and outcome."""
    out = []
    for r in res:
        if not r["reviews"]:
            continue
        for cat in ("ALL", "SHORT", "MID", "LONG"):
            rv = [x for x in r["reviews"] if cat in ("ALL", x["category"])]
            if not rv:
                continue
            el = [x for x in rv if x["eligible"]]
            sc = [x for x in el if x["scored"]]
            dif = [float(x["scored"]["extension_minus_exit_usd"]) for x in sc]
            regimes: dict[str, list[float]] = {}
            for x in sc:
                regimes.setdefault(x["regime"] or "n/a", []).append(float(x["scored"]["extension_minus_exit_usd"]))
            codes: dict[str, int] = {}
            for x in rv:
                codes[f"{x['outcome']}:{x['code']}"] = codes.get(f"{x['outcome']}:{x['code']}", 0) + 1
            out.append({"symbol": r["symbol"], "split": r["split"], "variant": r["variant"], "multiplier": r["multiplier"], "category": cat, "scheduled_reviews": len(rv),
                        "early_exits": r["early_exits"] if cat == "ALL" else None, "eligible": len(el), "approved": sum(1 for x in rv if x["outcome"] == "approved"),
                        "scored": len(sc), "sum_extension_minus_exit_usd": sum(dif), "mean_usd": sum(dif) / len(dif) if dif else None,
                        "worse_share_pct": 100 * sum(1 for v in dif if v < 0) / len(dif) if dif else None, "worst_usd": min(dif) if dif else None,
                        "extra_drawdown_usd": sum(float(x["scored"]["extra_drawdown_usd"]) for x in sc), "extra_days": sum(x["scored"]["extra_seconds"] for x in sc) / 86400,
                        "by_regime": {k: {"n": len(v), "sum_usd": sum(v)} for k, v in regimes.items()}, "codes": codes})
    return out


_ = MID

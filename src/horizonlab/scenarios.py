"""Named offline scenarios. Market data, forecasts and signals come from fixtures/scenarios/*.json.

Signals and forecast values are scripted; admission, orders, fills, ledger, extension policy and reporting are the
production code. These runs verify behaviour. They say nothing about trading performance.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from .clock import VirtualClock
from .config import ROOT, Category, CostConfig, ExtensionConfig, Mode, RiskConfig, RunConfig, DEFAULT_HORIZONS
from .costs import offline_rules
from .db import Store
from .engine import Engine, ReplayMarket, register_run
from .forecasting import ErrorHistory, Forecast, ForecastBook, RETURN_DIGITS, HORIZON_TEXT
from .market import InstrumentData
from .simbroker import SimBroker
from .strategies import Regime, Signal
from .util import D, D0, D1, epoch, from_epoch, parse_iso

FIXTURES = ROOT / "fixtures" / "scenarios"
SCENARIOS = {
    "case1_right_direction_losing_trade": "Right direction, losing trade",
    "case3a_extension_succeeds": "Successful extension",
    "case3b_extension_fails": "Failed extension",
    "case3c_extension_denied": "Denied extension (uncertainty too high)",
    "pending_annual_outcome": "Yearly position with a pending forecast",
}


class ScriptedSignals:
    def __init__(self, spec: dict[str, Any]):
        self.entries = {(e["at"], e["category"]): e for e in spec.get("entries", [])}
        self.breaks = spec.get("thesis_broken_from")
        self.engine: Engine | None = None

    def scan(self, sym, cat, session, bar, kv, put):
        at = self.engine.now()
        key = next((k for k in self.entries if parse_iso(k[0]) <= at < parse_iso(k[0]) + timedelta(minutes=5) and k[1] == cat.value), None)
        if key is None:
            return Regime.ABSTAIN, {}, Signal("scripted", 0, "REGIME_ABSTAIN"), None
        e = self.entries[key]
        inputs = {"fixture": True} | ({"fixed_qty": e["qty"]} if e.get("qty") else {})
        return Regime.BULL_TREND, {"fixture": True}, Signal(e.get("strategy", "scripted"), e.get("direction", 1), "FIXTURE_ENTRY", e["thesis"], e["invalidation"],
                                                           float(e["stop_distance"]), None, inputs), None

    def thesis(self, t, session, bar):
        if self.breaks and self.engine.now() >= parse_iso(self.breaks["at"]):
            return True, self.breaks["why"], {"fixture": True}
        return False, "", {}


class ScriptedBook(ForecastBook):
    """Fixture forecasts pushed through the production scoring and persistence code."""

    def __init__(self, book_id: str, data: dict[str, InstrumentData], spec: dict[str, Any], cfg):
        self.book_id, self.cfg, self.kind, self.data = book_id, cfg, "fixture", data
        self.items, self._by, self._times, self.linked, self.fits = [], {}, {}, [], {}
        self.spec = spec
        for f in spec["forecasts"]:
            for m in ("zero", "ridge"):
                self._add(self._make(f, m))

    def _make(self, f: dict[str, Any], model: str) -> Forecast:
        d = self.data[f["symbol"]]
        at, mat = parse_iso(f["issued_at"]), parse_iso(f["matures_at"])
        i = d.pos_close[epoch(at)]
        x = Forecast(f"{self.book_id}:{f['symbol']}:{f['horizon']}:{model}:{at:%Y%m%dT%H%M}", f["symbol"], f["horizon"], model, "ISSUED", at, mat,
                     D(float(d.c[i])), D(f["predicted"]) if model == "ridge" else D0, d.vintage(i),
                     {"horizon_text": f.get("text") or HORIZON_TEXT[f["horizon"]], "model_version": "fixture" if model == "ridge" else "zero-change-1.0.0",
                      "note": "scripted fixture value" if model == "ridge" else "baseline"})
        self._observe(x, d)
        return x

    @staticmethod
    def _observe(x: Forecast, d: InstrumentData) -> None:
        k = d.pos_close.get(epoch(x.matures_at))
        if k is not None:
            x.observed, x.score_status, x.scored_at = D(float(d.c[k])), "SCORED", x.matures_at
            x.actual = (x.observed / x.reference - 1).quantize(RETURN_DIGITS)
        elif d.cl[-1] > epoch(x.matures_at):
            x.score_status, x.scored_at = "MISSING", x.matures_at

    def continuation(self, symbol, horizon, ts, target, link, tag):
        c = self.spec.get("continuation")
        if not c:
            return None
        d = self.data[symbol]
        if epoch(ts) not in d.pos_close:                   # same rule as the production book: no fresh reference, no forecast
            return Forecast(f"{tag}:{horizon}:fixture", symbol, horizon, "ridge", "ABSTAINED", ts, target, None, None, "none",
                            {"horizon_text": HORIZON_TEXT[horizon], "abstain_reason": "reference price missing or stale at the review"}, links_to=link)
        ref = D(float(d.c[d.pos_close[epoch(ts)]]))
        pred = D(c["expected_price"]) / ref - 1
        x = Forecast(f"{tag}:{horizon}:fixture", symbol, horizon, "ridge", "ISSUED", ts, target, ref, pred, d.vintage(d.pos_close[epoch(ts)]),
                     {"horizon_text": HORIZON_TEXT[horizon], "model_version": "fixture", "note": "injected deterministic estimate"}, links_to=link)
        self._observe(x, d)
        self.linked.append(x)
        return x

    def prior_errors(self, symbol, horizon, direction, ts):
        e = self.spec.get("errors", [])
        return ErrorHistory([D(v) for v in e], "synthetic fixture errors, non overlapping by construction", len(e))


def bars_frame(rows: list[list[Any]]) -> pd.DataFrame:
    out = []
    for r in rows:
        o = parse_iso(r[0])
        out.append((epoch(o), epoch(o) + 1800, *[float(v) for v in r[1:5]], 0.0))
    return pd.DataFrame(out, columns=InstrumentData.COLS)


def generated_path(spec: dict[str, Any]) -> pd.DataFrame:
    """Two bars per session around the review, on a deterministic straight line. Used by the annual scenario."""
    from .calendars import get_calendar
    cal = get_calendar(spec["calendar"])
    ss = [s for s in cal.between(parse_iso(spec["from"]), parse_iso(spec["to"]))]
    out, p, step = [], Decimal(spec["start_price"]), Decimal(spec["step_per_session"])
    for s in ss:
        rv = epoch(cal.review_time(s))
        q = float(p)
        out += [(rv - 1800, rv, q, q, q, q, 0.0), (rv, rv + 1800, q, q, q, q, 0.0)]
        p += step
    return pd.DataFrame(out, columns=InstrumentData.COLS)


def load_spec(name: str) -> dict[str, Any]:
    spec = json.loads((FIXTURES / f"{name}.json").read_text())
    if "extends" in spec:
        base = load_spec(spec["extends"])
        base.update({k: v for k, v in spec.items() if k != "extends"})
        if "extra_bars" in spec:
            base["bars"] = [b for b in base["bars"] if b[0] < spec["extra_bars"][0][0]] + spec["extra_bars"]
        return base
    return spec


def build(store: Store, spec: dict[str, Any], run_id: str, *, broker_factory=None, label: str | None = None) -> Engine:
    sym, clock = spec["symbol"], VirtualClock(parse_iso(spec["start"]))
    df = bars_frame(spec["bars"]) if "bars" in spec else generated_path(spec["path"])
    data = {sym: InstrumentData(sym, df, source="fixture: exact synthetic prices", synthetic=True)}
    r = replace(offline_rules(sym), source="scenario fixture", **{k: (Decimal(v) if k not in ("fee_schedule", "fee_asset") and isinstance(v, str) else v)
                                                                 for k, v in spec["rules"].items()})
    rules = {sym: r}
    hz = {c: h.model_copy(update={k: (Decimal(v) if isinstance(v, str) and k.endswith(("fraction", "mult", "bps")) else v)
                                  for k, v in spec.get("horizons", {}).get(c.value, {}).items()}) for c, h in DEFAULT_HORIZONS.items()}
    cfg = RunConfig(label=label or spec["label"], mode=Mode.OFFLINE, symbols=(sym,), horizons=hz, synthetic=True,
                    risk=RiskConfig(**{k: Decimal(v) if isinstance(v, str) else v for k, v in spec.get("risk", {}).items()}),
                    extension=ExtensionConfig(**spec.get("extension", {})), costs=CostConfig())
    market = ReplayMarket(data, rules)
    market.start(parse_iso(spec["start"]))
    book = ScriptedBook(f"{run_id}-book", data, spec, cfg.forecast)
    if store.one("SELECT 1 FROM runs WHERE run_id=?", (run_id,)) is None:
        register_run(store, cfg, run_id, parse_iso(spec["start"]), experiment="scenarios", rules=rules, book_id=book.book_id,
                     manifest={sym: {"source": "fixture", "fingerprint": data[sym].fingerprint, "bars": len(data[sym])}},
                     assumptions={"note": "Exact synthetic values for behaviour checks. Not trading performance.",
                                  "stubs": "Signals, forecasts and prior errors are scripted; the engine, ledger and policy are the production code."})
    broker = (broker_factory or SimBroker)(data, rules, cfg.costs, lambda: {"USD": D1, "USDT": D1}, clock.now)
    sig = ScriptedSignals(spec)
    eng = Engine(store, cfg, run_id, market, broker, book, clock, signals=sig, start=parse_iso(spec["start"]), end=parse_iso(spec["end"]))
    sig.engine = eng
    return eng


def run_scenario(store: Store, name: str, run_id: str | None = None) -> Engine:
    spec = load_spec(name)
    eng = build(store, spec, run_id or name)
    eng.run(parse_iso(spec["start"]), parse_iso(spec["end"]))
    end = parse_iso(spec["end"])
    eng.finish(end)
    book: ScriptedBook = eng.provider
    for x in book.items:                    # keep only what was knowable by the end of the run
        if x.scored_at and x.scored_at > end:
            x.score_status = None
    book.persist(store, parse_iso(spec["start"]), {"source": "fixture"})
    return eng


_ = (Path, datetime, Category, from_epoch)

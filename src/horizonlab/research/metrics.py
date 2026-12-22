"""Performance metrics. Formulas, denominators and N/A rules are listed in docs/METRICS.md.

Returns use marked equity on the common valuation clock (00:00 UTC every calendar day, closed venues keep their last
valid quote), so annualisation uses 365 observations per year for every portfolio.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from decimal import Decimal
from typing import Any

import numpy as np

from ..util import D, D0, parse_iso

PER_YEAR = 365
MIN_OBS = 60


def na(why: str) -> dict[str, str]:
    return {"na": why}


def equity_series(c: sqlite3.Connection, run_id: str, until: str | None = None) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray]:
    rows = c.execute("SELECT known_at, equity_usd, nlv_usd, flows_usd FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' AND known_at<=? ORDER BY snapshot_id",
                     (run_id, until or "9999")).fetchall()
    return [r[0] for r in rows], *(np.array([float(r[k]) for r in rows]) for k in (1, 2, 3))


def drawdown(eq: np.ndarray) -> float:
    if len(eq) == 0:
        return 0.0
    hw = np.maximum.accumulate(eq)
    return float(np.max(1 - eq / hw))


def compute(c: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    c.row_factory = sqlite3.Row
    init = sum((D(r[0]) for r in c.execute("SELECT initial_usd FROM sleeves WHERE run_id=?", (run_id,))), D0)
    ts, eq, nlv, flows = equity_series(c, run_id)
    out: dict[str, Any] = {"run_id": run_id, "initial_usd": str(init)}
    if not ts:
        return out | {"note": "no snapshots"}
    last = c.execute("SELECT * FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' ORDER BY snapshot_id DESC LIMIT 1", (run_id,)).fetchone()
    e1, n1, f1 = D(last["equity_usd"]), D(last["nlv_usd"]), D(last["flows_usd"])
    out |= {"first": ts[0], "last": ts[-1], "equity_usd": str(e1), "nlv_usd": str(n1), "residual_usd": last["residual_usd"], "net_usd": str(e1 - init - f1),
            "net_nlv_usd": str(n1 - init - f1), "net_pct": float((e1 - init - f1) / init * 100)}
    prev = np.r_[float(init), eq[:-1]]
    r = (eq - np.diff(flows, prepend=0.0)) / prev - 1
    years = (parse_iso(ts[-1]) - parse_iso(ts[0])).days / 365
    sd = r.std(ddof=1) if len(r) > 1 else 0.0
    mdd = drawdown(np.r_[float(init), eq])
    out["max_drawdown_pct"] = 100 * mdd
    down = np.sqrt(np.mean(np.minimum(r, 0) ** 2)) if len(r) else 0.0
    out["sharpe"] = float(r.mean() / sd * np.sqrt(PER_YEAR)) if len(r) >= MIN_OBS and sd > 0 else na("needs 60 daily returns with variation")
    out["sortino"] = float(r.mean() / down * np.sqrt(PER_YEAR)) if len(r) >= MIN_OBS and down > 0 else na("needs 60 daily returns and some negative days")
    cagr = (eq[-1] / float(init)) ** (1 / years) - 1 if years >= 1 and eq[-1] > 0 else None
    out["cagr_pct"] = 100 * cagr if cagr is not None else na("needs one full year")
    out["calmar"] = cagr / mdd if cagr is not None and mdd > 0 else na("needs one full year and a drawdown")
    snaps = c.execute("SELECT exposure_usd, equity_usd, cash_usd FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO'", (run_id,)).fetchall()
    ex = np.array([float(s[0]) for s in snaps]) / np.maximum(np.array([float(s[1]) for s in snaps]), 1e-12)
    out["average_exposure_pct"], out["days_invested_pct"] = 100 * float(ex.mean()), 100 * float((ex > 0.02).mean())

    # trades
    marks = {m["trade_id"]: m for m in c.execute("SELECT m.* FROM trade_marks m JOIN (SELECT trade_id, MAX(known_at) k FROM trade_marks WHERE run_id=? GROUP BY trade_id) x "
                                                 "ON m.trade_id=x.trade_id AND m.known_at=x.k WHERE m.run_id=?", (run_id, run_id))}
    closed, opened, cat, cost = [], [], defaultdict(lambda: [0, D0]), defaultdict(lambda: D0)
    hold_days = []
    for t in c.execute("SELECT * FROM trades WHERE run_id=? AND status IN ('OPEN','CLOSED')", (run_id,)):
        d = json.loads(t["doc"])
        net = D(marks[t["trade_id"]]["net_marked_usd"]) if t["trade_id"] in marks else D0
        for k in ("fees_usd", "spread_cost_usd", "slippage_cost_usd", "financing_usd", "dividends_usd"):
            cost[k] += D(d[k])
        cat[t["category"]][0] += 1
        cat[t["category"]][1] += net
        if t["status"] == "CLOSED":
            closed.append(net)
            hold_days.append((parse_iso(d["closed_at"]) - parse_iso(d["opened_at"])).total_seconds() / 86400)
        else:
            opened.append(D(marks[t["trade_id"]]["net_nlv_usd"]) if t["trade_id"] in marks else D0)
            hold_days.append((parse_iso(ts[-1]) - parse_iso(d["opened_at"])).total_seconds() / 86400)
    wins, losses = [x for x in closed if x > 0], [x for x in closed if x <= 0]
    out |= {"closed_trades": len(closed), "open_trades": len(opened), "open_losers": sum(1 for x in opened if x < 0), "open_net_after_costs_usd": str(sum(opened, D0)),
            "win_rate_pct": 100 * len(wins) / len(closed) if closed else na("no closed trades"),
            "expectancy_usd": float(sum(closed, D0) / len(closed)) if closed else na("no closed trades"),
            "profit_factor": float(sum(wins, D0) / -sum(losses, D0)) if losses and sum(losses, D0) < 0 else na("needs at least one losing closed trade"),
            "trade_days_committed": float(sum(hold_days)), "by_category": {k: {"trades": v[0], "net_usd": str(v[1])} for k, v in sorted(cat.items())},
            "realized_closed_usd": str(sum(closed, D0))}
    out["costs_usd"] = {k.removesuffix("_usd"): str(v) for k, v in cost.items()}
    out["costs_note"] = "spread and slippage are already inside fill prices; fees and financing are separate cash movements"
    out["total_cost_usd"] = str(cost["fees_usd"] + cost["spread_cost_usd"] + cost["slippage_cost_usd"] - cost["financing_usd"])
    notional = D0
    for f in c.execute("SELECT qty, price, detail, symbol FROM fills WHERE run_id=?", (run_id,)):
        d = json.loads(f["detail"])
        base_usd = f["symbol"].startswith("USD_")
        notional += D(f["qty"]) * (Decimal(1) if base_usd else D(f["price"]) * D(d["quote_usd_rate"]))
    out["turnover_x"] = float(notional / D(float(eq.mean()))) if eq.mean() > 0 else na("no equity")
    dec = Counter({(a, code): n for a, code, n in c.execute("SELECT action, reason_code, COUNT(*) FROM decisions WHERE run_id=? GROUP BY 1,2", (run_id,))})
    out["skipped"] = sum(n for (a, _), n in dec.items() if a == "SKIP")
    out["skip_reasons"] = dict(Counter({code: n for (a, code), n in dec.items() if a == "SKIP"}).most_common(12))
    out["halts"] = {k: n for k, n in c.execute("SELECT kind, COUNT(*) FROM incidents WHERE run_id=? AND kind LIKE '%HALT' AND status='OPEN' GROUP BY 1", (run_id,))}
    out["reconciliation"] = {k: n for k, n in c.execute("SELECT status, COUNT(*) FROM reconciliations WHERE run_id=? GROUP BY 1", (run_id,))}
    return out


def block_bootstrap_sum(x: np.ndarray, block: int = 21, reps: int = 2000, seed: int = 7) -> dict[str, float]:
    """Moving block bootstrap interval for the sum of a daily dollar series."""
    n = len(x)
    if n < 2 * block:
        return {"na": "series too short"}
    rng = np.random.Generator(np.random.PCG64(seed))
    k = int(np.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(reps, k))
    cs = np.r_[0.0, np.cumsum(x)]
    tot = (cs[starts + block] - cs[starts]).sum(axis=1) * n / (k * block)
    lo, hi = np.percentile(tot, [5, 95])
    return {"sum": float(x.sum()), "p05": float(lo), "p95": float(hi), "block_days": block, "reps": reps}


def forecast_table(items: list[Any], start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    """Challenger versus baseline on exactly the same observations, with coverage of the whole opportunity set."""
    from ..util import iso
    g: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(lambda: defaultdict(dict))
    for x in items:
        if (start and iso(x.issued_at) < start) or (end and iso(x.issued_at) > end):
            continue
        g[(x.symbol, x.horizon)][x.model][x.issued_at] = x
    out = []
    for (sym, h), m in sorted(g.items()):
        z, r = m["zero"], m["ridge"]
        scored = [(r[t], z[t]) for t in sorted(r) if t in z and r[t].score_status == "SCORED" and z[t].score_status == "SCORED" and (end is None or iso(r[t].matures_at) <= end)]
        eff, last = 0, None
        coh: list[float] = []
        for a, b in scored:
            if last is None or a.issued_at >= last:
                eff, last = eff + 1, a.matures_at
                coh.append(float(abs(a.predicted - a.actual) - abs(b.predicted - b.actual)))
        row = {"symbol": sym, "horizon": h, "opportunities": len(r), "issued": sum(1 for x in r.values() if x.status == "ISSUED"),
               "abstained": sum(1 for x in r.values() if x.status == "ABSTAINED"), "matured": sum(1 for x in r.values() if x.score_status and (end is None or iso(x.matures_at) <= end)),
               "scored": len(scored), "missing": sum(1 for x in r.values() if x.score_status == "MISSING"), "nonoverlapping": eff,
               "pending": sum(1 for x in r.values() if x.status == "ISSUED" and not (x.score_status and (end is None or iso(x.matures_at) <= end)))}
        if scored:
            e1, e0 = np.array([float(a.predicted - a.actual) for a, _ in scored]), np.array([float(b.predicted - b.actual) for _, b in scored])
            pr, ac = np.array([float(a.predicted) for a, _ in scored]), np.array([float(a.actual) for a, _ in scored])
            tol = 1e-4
            mv = np.abs(ac) > tol
            row |= {"ridge_mae_pct": 100 * np.abs(e1).mean(), "zero_mae_pct": 100 * np.abs(e0).mean(), "ridge_bias_pct": 100 * e1.mean(),
                    "mae_change_pct_points": 100 * (np.abs(e1).mean() - np.abs(e0).mean()), "direction_hit_pct": 100 * float((np.sign(pr[mv]) == np.sign(ac[mv])).mean()) if mv.any() else None,
                    "always_up_hit_pct": 100 * float((ac[mv] > 0).mean()) if mv.any() else None}
            if len(coh) >= 8:
                rng = np.random.Generator(np.random.PCG64(7))
                b = np.array(coh)[rng.integers(0, len(coh), size=(2000, len(coh)))].mean(axis=1) * 100
                row["mae_change_p05"], row["mae_change_p95"] = float(np.percentile(b, 5)), float(np.percentile(b, 95))
        row["evidence"] = ("none" if eff == 0 else "very sparse" if eff < 8 else "limited" if eff < 30 else "moderate" if eff < 250 else "larger sample") + f" ({eff} non overlapping)"
        out.append(row)
    return out

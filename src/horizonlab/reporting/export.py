"""CSV exports. Stable record ids, UTC times, full precision, and the currency in every money column name.

The trades file reconciles to the snapshot: starting money + sum(net_usd) + unassigned_usd = equity_usd in snapshot.csv.
"""
from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Any

from ..util import D0, ds, dumps
from .briefing import costs
from .read import Period, Reader, TradeView


def _csv(head: list[str], rows: list[list[Any]]) -> str:
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(head)
    for r in rows:
        w.writerow(["" if x is None else format(x, "f") if isinstance(x, Decimal) else x for x in r])
    return f.getvalue()


TRADE_COLS = ["trade_id", "run_id", "mode", "synthetic", "allocation", "symbol", "market", "category", "strategy", "direction", "status", "opened_at_utc", "closed_at_utc", "nominal_target_date", "original_deadline_utc",
              "active_deadline_utc", "hard_limit_utc", "extensions", "exit_reason", "overdue_since_utc", "entry_qty", "exit_qty", "open_qty", "price_currency", "entry_avg_price", "exit_avg_price", "mark_price", "marked_at_utc",
              "price_result_usd", "fees_usd", "spread_cost_usd", "slippage_cost_usd", "financing_usd", "dividends_usd", "net_usd", "net_after_exit_cost_estimate_usd", "period_net_usd", "open_value_usd", "entry_decision_id", "forecast_id"]


def trades_csv(r: Reader, ts: list[TradeView], p: Period) -> str:
    from ..config import INSTRUMENTS
    rows = []
    for t in ts:
        c = t.costs
        rows.append([t.id, r.run_id, r.run["mode"], r.run["synthetic"], t.sleeve_id, t.symbol, t.market, t.category, t.strategy, t.direction, t.status, t.opened_at, t.closed_at, t.nominal_target, t.original_deadline, t.active_deadline,
                     t.hard_limit, t.extensions, t.exit_reason, t.overdue_since, t.dec("entry_qty"), t.dec("exit_qty"), t.qty, INSTRUMENTS[t.symbol].quote, t.entry_price, t.exit_price, t.mark, t.marked_at, t.price_result, c["fees"],
                     c["spread"], c["slippage"], c["financing"], c["dividends"], t.net, t.net_after_exit, r.period_net(t, p), t.value, t.decision_id, t.doc.get("forecast_id")])
    return _csv(TRADE_COLS, rows)


def exports(r: Reader, p: Period, trades: list[TradeView] | None = None, filters: dict[str, Any] | None = None) -> dict[str, str]:
    """All files for one run at one moment. trades narrows trades, extensions and costs; decisions and forecasts follow the same symbols and categories."""
    ts = list(r.trades.values()) if trades is None else trades
    ids = {t.id for t in ts}
    f = {k: v for k, v in (filters or {}).items() if v}
    out = {"trades.csv": trades_csv(r, ts, p)}
    dec = [d for d in reversed(r.decisions(limit=10**9)) if p.start < d["known_at"] <= p.end and all(d[k] in f[k] for k in ("category", "symbol", "strategy") if k in f)]
    out["decisions.csv"] = _csv(["decision_id", "run_id", "at_utc", "scheduled_for_utc", "symbol", "category", "strategy", "strategy_version", "regime", "action", "reason_code", "reason", "trade_id", "forecast_id", "inputs_json"],
                                [[d["decision_id"], d["run_id"], d["known_at"], d["scheduled_for"], d["symbol"], d["category"], d["strategy"], d["strategy_version"], d["regime"], d["action"], d["reason_code"], d["reason"], d["trade_id"],
                                  d["forecast_id"], dumps(d["detail"])] for d in dec])
    fc = [x for x in r.forecasts() if "symbol" not in f or x["symbol"] in f["symbol"]]
    out["forecast_scores.csv"] = _csv(["forecast_id", "symbol", "horizon", "model", "kind", "status", "issued_at_utc", "information_cutoff_utc", "matures_at_utc", "reference_price", "predicted_return", "target_price", "score_status", "scored_at_utc",
                                       "observed_price", "actual_return", "abs_error", "direction_correct", "data_vintage", "continues_forecast_id"],
                                      [[x["forecast_id"], x["symbol"], x["horizon"], x["model"], x["kind"], x["status"], x["issued_at"], x["information_cutoff"], x["matures_at"], x["reference_price"], x["predicted_return"], x["target_price"],
                                        x["score_status"] or ("PENDING" if x["status"] == "ISSUED" else ""), x["scored_at"], x["observed_price"], x["actual_return"], x["abs_error"], x["direction_correct"], x["data_vintage"], x["links_to"]] for x in fc])
    rows = []
    for v in r.reviews:
        if v["trade_id"] in ids:
            d, h, s = v["detail"], v["detail"].get("hold", {}), v["scored"] or {}
            rows.append([v["review_id"], v["trade_id"], v["symbol"], v["category"], v["known_at"], v["outcome"], v["reason_code"], v["reason"], bool(v["eligible"]), d["policy"], d["original_deadline"], d["revised_deadline"], d["loss_kind"],
                         d["exit_now"]["lifetime_usd"], h.get("lifetime_usd"), d.get("incremental_usd"), d.get("uncertainty_usd"), d.get("conservative_usd"), d.get("hurdle_usd"), h.get("forecast_id"), d.get("errors", {}).get("count"),
                         "SCORED" if s else "PENDING" if v["eligible"] else "NOT_COMPARED", s.get("exit_on_schedule_net_usd"), s.get("extended_net_usd"), s.get("extension_minus_exit_usd"), s.get("extra_seconds"), s.get("extra_drawdown_usd")])
    out["extensions.csv"] = _csv(["review_id", "trade_id", "symbol", "category", "at_utc", "outcome", "reason_code", "reason", "eligible", "policy", "original_deadline_utc", "revised_deadline_utc", "loss_kind", "exit_now_estimate_usd",
                                  "hold_estimate_usd", "incremental_estimate_usd", "uncertainty_deduction_usd", "conservative_estimate_usd", "hurdle_usd", "continuation_forecast_id", "error_sample_size", "comparison_status", "exit_on_schedule_net_usd",
                                  "extended_net_usd", "extension_minus_exit_usd", "extra_seconds", "extra_drawdown_usd"], rows)
    rows = []
    for x in r.docs("SELECT * FROM fills WHERE run_id=? ORDER BY rowid", r.run_id):
        d = x["detail"]
        for tid, q in x["allocations"]:
            if tid in ids:
                share = Decimal(q) / Decimal(x["qty"])
                for kind, inside in (("fee", False), ("spread", True), ("slippage", True)):
                    v = Decimal(d[f"{kind}_usd"]) * share
                    if v:
                        rows.append([f"{x['fill_id']}:{kind}:{tid.rsplit(':', 1)[-1]}", tid, x["known_at"], kind, -v, "inside the fill price" if inside else "separate cash movement", x["fill_id"]])
    for x in r.q("SELECT * FROM cash_entries WHERE run_id=? AND kind IN ('financing','dividend') AND trade_id IS NOT NULL ORDER BY rowid", r.run_id):
        if x["trade_id"] in ids:
            rows.append([x["entry_id"], x["trade_id"], x["known_at"], x["kind"], Decimal(x["amount"]) * Decimal(x["usd_rate"]), "separate cash movement", x["event_id"]])
    out["costs.csv"] = _csv(["cost_id", "trade_id", "at_utc", "kind", "amount_usd", "how_it_is_counted", "source_record"], rows)
    g, c, n = r.grid(Period("all", "", r.run["started_at"], r.at)), costs(r, ts), r.now
    net = sum((t.net or D0 for t in ts), D0)
    out["snapshot.csv"] = _csv(["snapshot_id", "run_id", "at_utc", "as_of_utc", "starting_money_usd", "cash_usd", "inventory_usd", "equity_usd", "net_after_exit_cost_estimate_usd", "trades_in_export", "trades_net_usd", "trades_outside_export_net_usd",
                                "unassigned_usd", "total_cost_usd", "period", "filters"],
                               [[n["snapshot_id"] if n else None, r.run_id, n["known_at"] if n else None, r.at, r.initial, n["cash_usd"] if n else ds(r.initial), n["inventory_usd"] if n else "0", ds(r.equity), n["nlv_usd"] if n else None, len(ts), net,
                                 g["trade_net"] - net, g["unassigned_net"], c["total"], p.key, dumps(f)]])
    return out

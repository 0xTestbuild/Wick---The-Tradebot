"""One run as a single JSON file, for a private web page that shows the dashboard's records in any browser.

The words and numbers come from the same functions as the dashboard and the reports. The page is a copy of one moment: it reads no
database, contacts nobody and can never send an order. A file that seems to hold an account number or a token is refused.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..util import D, D0
from .briefing import Section, activity_section, books_section, compare_section, comparisons, cost_section, forecast_section, metrics_section, money_section, next_section, open_section, status_section
from .read import STATUS_LABEL, Reader, TradeView, periods
from .story import SHORT_LABEL, closed_story, exit_reason_text, open_story, stop_risk
from .text import exact, usd, when

MAX_POINTS = 400
SECRET = re.compile(r"\b\d{3}-\d{3}-\d{6,}-\d{3}\b|\b[0-9a-f]{32}-[0-9a-f]{32}\b|Bearer\s", re.I)       # OANDA account number, OANDA token, any token header


def _section(s: Section) -> dict[str, Any]:
    return {"title": s.title, "lines": [[x.text, x.basis] for x in s.lines], "table": s.table, "note": s.note}


def _thin(rows: list[Any], most: int = MAX_POINTS) -> list[Any]:
    """Evenly spaced points. The first and the last stay, and no value is averaged or made up."""
    if len(rows) <= most:
        return rows
    return [rows[round(i * (len(rows) - 1) / (most - 1))] for i in range(most)]


def _line(r: Reader, run_id: str) -> list[list[Any]]:
    rows = r.q("SELECT known_at, equity_usd FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' ORDER BY snapshot_id", run_id)
    return _thin([[x["known_at"], round(float(x["equity_usd"]), 4)] for x in rows])


def _trade(r: Reader, t: TradeView) -> dict[str, Any]:
    story = closed_story(r, t) if t.status == "CLOSED" else open_story(r, t)
    return {"id": t.short_id, "symbol": t.symbol, "plan": SHORT_LABEL[t.category], "status": STATUS_LABEL[t.status], "opened": t.opened_at, "closed": t.closed_at, "deadline": t.active_deadline,
            "exit": exit_reason_text(t.exit_reason) if t.exit_reason else "", "net": None if t.net is None else float(t.net), "net_text": usd(t.net, True) if t.net is not None else "n/a", "costs_text": usd(t.total_cost),
            "story": [[x.text, x.basis] for x in story]}


def webdata(r: Reader) -> dict[str, Any]:
    ps = periods(r.run["started_at"], r.at)
    risks = [stop_risk(t) for t in r.real_trades if t.held]
    risk = "no stop set" if None in risks else usd(-sum((x for x in risks if x is not None), D0), True)
    nlv = D(r.now["nlv_usd"]) if r.now else r.initial
    base = r.initial + r.money_change(ps["all"])["flows"]

    def money(x: Decimal, signed: bool = False) -> dict[str, str]:
        return {"text": usd(x, signed), "exact": exact(x)}

    return {
        "format": 1, "made_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "at": r.at, "at_text": when(r.at), "run_id": r.run_id, "label": r.run["label"], "mode": r.run["mode"], "synthetic": bool(r.run["synthetic"]),
        "allocation": r.profile_label, "symbols": r.run["config"]["symbols"], "valued": r.now is not None,
        "start": money(r.initial), "total": money(r.equity), "total_change": money(r.equity - base, True), "if_sold": money(nlv), "if_sold_change": money(nlv - base, True), "risk": risk,
        "periods": [{"key": p.key, "label": p.label, "change": money(r.money_change(p)["net"], True), "realized": money(r.realized(p), True),
                     "money": _section(money_section(r, p)), "activity": _section(activity_section(r, p)), "forecasts": _section(forecast_section(r, p)), "books": _section(books_section(r, p))} for p in ps.values()],
        "open": _section(open_section(r)), "compare": _section(compare_section(r)), "status": _section(status_section(r)), "next": _section(next_section(r, 6)),
        "costs": _section(cost_section(r, ps["all"])), "metrics": _section(metrics_section(r)),
        "series": {"run": _line(r, r.run_id), "passive": next((_line(r, c["run_id"]) for c in comparisons(r) if c["kind"] == "passive"), [])},
        "trades": [_trade(r, t) for t in reversed(r.real_trades)]}


def write_webdata(path: Path | str, run_id: str, out: Path | str) -> dict[str, Any]:
    with Reader(path, run_id) as r:
        d = webdata(r)
    text = json.dumps(d, ensure_ascii=False, separators=(",", ":"), default=str)
    if SECRET.search(text):
        raise SystemExit("Refused: the records seem to hold an account number or a token. Nothing was written.")
    Path(out).write_text(text, encoding="utf-8")
    return d

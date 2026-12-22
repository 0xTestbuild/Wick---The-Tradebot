"""Where could my portfolio be next? Three scenarios per end date, all positions valued at one common time.

Assumptions, repeated on screen:
  base      the latest recorded forecast for that horizon happens exactly, starting from the current price
  downside  every open position does worse at the same time: the 10th percentile of past forecast errors
  upside    every open position does better at the same time: the 90th percentile
  A position whose planned exit comes first is turned into cash on that date; the move builds up evenly until then.
  With fewer than MIN_MATURED scored forecasts the range uses the protective stop distance instead.
These are scenarios. No probability is attached to a portfolio value, because the joint behaviour was never validated.
"""
from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal
from typing import Any

from ..calendars import get_calendar
from ..config import INSTRUMENTS
from ..util import D, D0, add_months, iso, parse_iso
from .read import Reader, TradeView
from .story import quote_usd

MIN_MATURED = 30
SPANS = (("session", "Next session", "SESSION_1"), ("month", "In one month", "MONTH_1"), ("year", "In one year", "YEAR_1"))
STRESS = Decimal("0.20")


def end_time(r: Reader, key: str) -> datetime:
    t = parse_iso(r.at)
    if key == "session":
        return max(get_calendar(INSTRUMENTS[s].calendar).next_review(t) for s in r.run["config"]["symbols"])
    d = add_months(t.date(), 1 if key == "month" else 12)
    return t.replace(year=d.year, month=d.month, day=d.day)


def error_range(r: Reader, symbol: str, horizon: str) -> dict[str, Any]:
    """Past signed errors (actual minus predicted) known at the moment shown."""
    rows = r.q("SELECT f.issued_at, f.matures_at, s.error, s.actual_return, f.predicted_return FROM forecasts f JOIN forecast_scores s USING(forecast_id) WHERE f.book_id=? AND f.symbol=? AND f.horizon=? "
               "AND f.model='ridge' AND s.status='SCORED' ORDER BY f.issued_at", r.run["book_id"], symbol, horizon)
    e = sorted(D(x["actual_return"]) - D(x["predicted_return"]) for x in rows)
    n, last = 0, ""
    for x in rows:
        if x["issued_at"] >= last:
            n, last = n + 1, x["matures_at"]
    if len(e) < MIN_MATURED:
        return {"matured": len(e), "independent": n, "low": None, "high": None}
    pick = lambda q: e[max(0, math.ceil(q * len(e)) - 1)]          # noqa: E731
    return {"matured": len(e), "independent": n, "low": pick(0.10), "high": pick(0.90)}


def pnl(t: TradeView, move: Decimal) -> Decimal:
    """Dollar change of an open position for a price move, before selling costs."""
    if t.mark is None:
        return D0
    v = t.qty * t.mark * move * quote_usd(t)
    return v / (1 + move) if INSTRUMENTS[t.symbol].quote == "JPY" else v


def project(r: Reader) -> list[dict[str, Any]]:
    out, now = [], parse_iso(r.at)
    held = [t for t in r.real_trades if t.held and t.qty]
    for key, label, hz in SPANS:
        end = end_time(r, key)
        rows, tot = [], {"down": D0, "base": D0, "up": D0}
        for sym in r.run["config"]["symbols"]:
            f = r.latest_forecast(sym, hz, "ridge")
            p = D(f["predicted_return"]) if f and f["predicted_return"] is not None else None
            er = error_range(r, sym, hz)
            mine = [t for t in held if t.symbol == sym]
            if not mine:
                rows.append({"symbol": sym, "trade_id": None, "owned": False, "forecast_id": f and f["forecast_id"], "predicted": p, **er, "down": D0, "base": D0, "up": D0,
                             "note": "Not owned, so a price move earns or costs you nothing directly."})
            for t in mine:
                stop_at = min(parse_iso(t.active_deadline), end) if t.active_deadline else end
                sold = bool(t.active_deadline) and parse_iso(t.active_deadline) <= end
                frac = Decimal(max(0.0, min(1.0, (stop_at - now).total_seconds() / (end - now).total_seconds())))
                base = (p or D0) * frac
                if er["low"] is not None:
                    root = frac.sqrt()
                    lo, hi, basis = base + er["low"] * root, base + er["high"] * root, f"{er['matured']} past forecasts, {er['independent']} of them not overlapping"
                else:
                    dist = abs(1 - D(t.stop_price) / t.mark) if t.stop_price and t.mark else STRESS
                    lo, hi = base - dist, base + dist
                    basis = f"only {er['matured']} past forecasts, so the range is the distance to the protective stop" if t.stop_price else "illustrative 20% either way"
                if t.direction < 0:
                    lo, hi = hi, lo
                cost = (t.net - t.net_after_exit) if sold and t.net is not None and t.net_after_exit is not None else D0
                vals = {k: pnl(t, max(m, Decimal("-0.99"))) - cost for k, m in (("down", lo), ("base", base), ("up", hi))}
                for k, v in vals.items():
                    tot[k] += v
                rows.append({"symbol": sym, "trade_id": t.id, "owned": True, "category": t.category, "forecast_id": f and f["forecast_id"], "predicted": p, **er, **vals, "sold_before_end": sold,
                             "note": (f"Planned exit {t.active_deadline[:10]} comes first; then cash. " if sold else "Still open at that date. " if t.category != "BENCH" else "Never sells. ") + f"Range from {basis}."
                             + ("" if p is not None else " No forecast is available, so the base case assumes no price change.")})
        out.append({"key": key, "label": label, "end": iso(end), "horizon": hz, "rows": rows, "start_equity": r.equity, **{k: r.equity + v for k, v in tot.items()}, "changes": tot,
                    "positions": len(held)})
    return out


ASSUMPTIONS = ("The base case assumes the latest recorded forecast for that horizon happens exactly, starting from the current price.",
               "Downside and upside move every open position against you, or for you, at the same time, by the 10th or 90th percentile of past forecast errors.",
               "A position whose planned exit comes first is sold on that date with estimated selling costs. No new trades and no extensions are assumed.",
               "Money in cash stays the same. Markets you do not own add zero.",
               "These are scenarios, not odds. No probability is given for the total, because it was never validated.")

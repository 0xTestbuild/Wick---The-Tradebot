"""Upcoming dates and operational alerts. Each alert says what is affected, what the bot does and what resumes it."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..calendars import get_calendar
from ..config import INSTRUMENTS
from ..util import iso, parse_iso
from .read import MARKET_LABEL, Reader
from .story import SHORT_LABEL, extension_to, venue_tz

SCAN_TEXT = {"session": "every session", "month": "first session of the month", "year": "first session of the year"}


def upcoming(r: Reader, days: int = 400) -> list[dict[str, Any]]:
    """Future dates as they stood at the moment shown, from the calendar and the recorded plans."""
    t, out = parse_iso(r.at), []
    cfg = r.run["config"]
    if cfg["benchmark"] == "none":
        for cal_name in dict.fromkeys(INSTRUMENTS[s].calendar for s in cfg["symbols"]):
            cal = get_calendar(cal_name)
            syms = [s for s in cfg["symbols"] if INSTRUMENTS[s].calendar == cal_name]
            for cat in ("SHORT", "MID", "LONG"):
                if cat in cfg["categories"]:
                    k = "year" if cat == "LONG" and cfg["long_preset"] == "annual_rebalance" else cfg["horizons"][cat]["schedule"]
                    out.append({"at": iso(cal.next_review(t, k)), "kind": "scan", "what": f"{SHORT_LABEL[cat]} entry scan ({SCAN_TEXT[k]}): {MARKET_LABEL[INSTRUMENTS[syms[0]].market]}", "category": cat, "symbol": ", ".join(syms), "trade_id": None,
                                "tz": str(cal.tz)})
    for x in r.real_trades:
        if not x.held or x.category == "BENCH":
            continue
        tz, name = venue_tz(x.symbol), f"{x.symbol} {SHORT_LABEL[x.category].lower()} trade {x.short_id}"
        base = {"category": x.category, "symbol": x.symbol, "trade_id": x.id, "tz": tz}
        if x.active_deadline:
            out.append(base | {"at": x.active_deadline, "kind": "exit review", "what": f"{'Extended' if x.extensions else 'Planned'} exit review: {name}"})
        nx = extension_to(r, x)
        if nx:
            out.append(base | {"at": nx, "kind": "possible extension", "what": f"Latest possible exit review if extended once: {name}"})
        if x.hard_limit:
            out.append(base | {"at": x.hard_limit, "kind": "hard limit", "what": f"Hard limit: {name}"})
        f = r.forecast(x.doc.get("forecast_id"))
        if f and f["matures_at"] > r.at:
            out.append(base | {"at": f["matures_at"], "kind": "forecast matures", "what": f"Entry forecast can be scored: {name}"})
    for cal_name in dict.fromkeys(INSTRUMENTS[s].calendar for s in cfg["symbols"]):
        cal = get_calendar(cal_name)
        for d in cal.holidays_between(t.date() + timedelta(days=1), t.date() + timedelta(days=60)):
            out.append({"at": f"{d}T00:00:00Z", "kind": "holiday", "what": f"Market holiday, no session: {'US equities' if cal_name == 'XNYS' else 'Currencies'}", "category": None, "symbol": None, "trade_id": None,
                        "tz": str(cal.tz)})
        if cal_name == "XNYS":
            s = cal.last_session_opened(t)
            for _ in range(42):
                s = cal.offset(s, 1)
                if (s.close - s.open) < timedelta(hours=6, minutes=30):
                    out.append({"at": iso(cal.review_time(s)), "kind": "early close", "what": "US equities close early; the review moves forward", "category": None, "symbol": None, "trade_id": None, "tz": str(cal.tz)})
    lim = iso(t + timedelta(days=days))
    return sorted((x for x in out if r.at < x["at"] <= lim), key=lambda x: (x["at"], x["kind"]))


def alerts(r: Reader) -> list[dict[str, Any]]:
    """Open problems at the moment shown. state is one of critical, warning, info."""
    out = []
    for i in r.open_incidents:
        crit = i["kind"] in ("RECONCILIATION_MISMATCH", "UNKNOWN_ORDER", "UNATTRIBUTED_CASH", "UNSELLABLE_POSITION", "EXIT_OVERDUE", "DRAWDOWN_HALT")
        out.append({"state": "critical" if crit else "warning", "kind": i["kind"], "what": i["message"], "action": i["action"], "resume": i["resume"], "since": i.get("since") or i["known_at"],
                    "symbol": i["symbol"], "trade_id": i["trade_id"], "ref": ("incident", i["incident_id"])})
    for f in r.feeds:
        if f["status"] in ("STALE", "NO DATA") and r.run["mode"] in ("paper", "shadow", "live"):
            out.append({"state": "warning", "kind": "STALE_PRICE", "what": f"The last {f['symbol']} price is from {f['quote_at'] or 'never'}.", "action": "No entry or exit is decided on an old price.",
                        "resume": "Resumes by itself with the next fresh price.", "since": f["quote_at"], "symbol": f["symbol"], "trade_id": None, "ref": ("run", r.run_id)})
    for t in r.trades.values():
        if t.status == "CLOSED" and t.qty != 0:
            out.append({"state": "info", "kind": "RESIDUAL", "what": f"{t.symbol} trade {t.short_id} left {abs(t.qty):f}, worth ${t.value:.8f}, below the venue's minimum order.",
                        "action": "It stays in the account and is counted in the total.", "resume": "It is sold together with the next sale of the same instrument in the same allocation.", "since": t.closed_at,
                        "symbol": t.symbol, "trade_id": t.id, "ref": ("trade", t.id)})
    x = r.last_reconciliation
    if x and x["status"] != "OK" and not any(a["kind"] == "RECONCILIATION_MISMATCH" for a in out):
        out.append({"state": "critical", "kind": "RECONCILIATION", "what": "The last comparison between the ledger and the venue did not match.", "action": "New entries are stopped.",
                    "resume": "Resumes after the difference is explained and a reconciliation passes.", "since": x["known_at"], "symbol": None, "trade_id": None, "ref": ("reconciliation", str(x["seq"]))})
    return out

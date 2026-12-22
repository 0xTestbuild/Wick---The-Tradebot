"""Read only dashboard. It opens database files with SQLite's read only mode, imports no engine, order or broker code, and makes no network request.

Start it with: python -m horizonlab dashboard
"""
from __future__ import annotations

import html
from datetime import UTC, date, datetime
from pathlib import Path

import streamlit as st

from horizonlab.calendars import get_calendar
from horizonlab.config import INSTRUMENTS, Settings
from horizonlab.dashboard import views
from horizonlab.dashboard.ui import CSS
from horizonlab.reporting import text
from horizonlab.reporting.briefing import snapshot_for
from horizonlab.reporting.read import MARKET_LABEL, Reader, last_snapshot, list_runs
from horizonlab.reporting.text import when
from horizonlab.util import parse_iso

VIEWS = {"Overview": views.overview, "Daily, monthly, yearly": views.books, "Trade details": views.trade, "Extension review": views.extension, "Forecasts": views.forecasts, "Performance and costs": views.performance,
         "Calendar and operations": views.operations}
DB_LABEL = {"offline": "Offline demo (invented prices)", "replay": "Historical study, BTC/USDT (genuine prices)", "replay_eurusd": "Historical study, EUR/USD (genuine prices)", "replay_spy": "Historical study, SPY (genuine prices)", "paper": "Paper account", "shadow": "Shadow run", "live": "Live account", "my_offline": "My replays (invented prices)",
            "my_replay": "My replays (genuine prices)"}
MODE = {"offline": "Offline demo", "replay": "Historical replay", "paper": "Paper, no real money", "shadow": "Shadow, no orders", "live": "LIVE"}


def databases(home: Path) -> list[Path]:
    order = list(DB_LABEL)
    fs = [f for f in home.glob("*.sqlite") if f.stem in DB_LABEL]
    return sorted(fs, key=lambda f: order.index(f.stem))


def first_state(dbs: list[Path]) -> None:
    """Links to records carry their state in the address."""
    q, s = st.query_params, st.session_state
    if s.get("ready"):
        return
    s["ready"] = True
    names = [d.stem for d in dbs]
    s["db"] = q["db"] if q.get("db") in names else names[0]
    s["run"] = q.get("run")
    s["view"] = q["view"] if q.get("view") in (*VIEWS, "Record") else "Overview"
    s["rec_kind"], s["rec_id"] = q.get("kind", ""), q.get("id", "")
    if q.get("trade"):
        s["trade"] = q["trade"]
    if q.get("at"):
        s["look_back"], s["look_day"] = True, date.fromisoformat(q["at"][:10])
        s["pinned"] = q["at"]
    st.query_params.clear()


def main() -> None:
    st.set_page_config(page_title="Horizon Lab", page_icon="📒", layout="wide")
    dark = False
    try:
        dark = st.context.theme.type == "dark"
    except Exception:                                                  # noqa: BLE001
        pass
    st.html(CSS.replace(".hl-dark ", "") if dark else CSS)
    s = Settings()
    text.DISPLAY["tz"] = s.display_timezone
    dbs = databases(Path(s.horizonlab_home))
    if not dbs:
        st.title("Horizon Lab")
        st.info("There is nothing to show yet. Build the offline demo first. It needs no account and no network.")
        st.code("python -m horizonlab demo", language="bash")
        return
    first_state(dbs)
    ss = st.session_state
    with st.sidebar:
        st.markdown("## Horizon Lab")
        st.caption("Read only. This page can never send an order.")
        db = st.selectbox("Records", [d.stem for d in dbs], format_func=DB_LABEL.get, key="db")
        path = next(d for d in dbs if d.stem == db)
        runs = {r["run_id"]: r for r in list_runs(path)}
        if not runs:
            st.info("This file holds no run yet.")
            return
        ids = sorted(runs, key=lambda i: (bool(runs[i]["is_comparison"]), list(runs).index(i)))
        if ss.get("run") not in runs:
            ss["run"] = ids[0]
        run = st.selectbox("Run", ids, format_func=lambda i: ("Comparison · " if runs[i]["is_comparison"] else "") + runs[i]["label"], key="run")
        if ss["view"] == "Record":
            view = "Record"
        else:
            view = st.radio("View", list(VIEWS), key="view")
        st.divider()
        ss["as_of"] = None
        last = last_snapshot(path, run)
        if last and st.toggle("Look back in time", key="look_back", help="Shows everything, the text included, as it was known at the last valuation of that day."):
            lo, hi = parse_iso(runs[run]["started_at"]).date(), parse_iso(last).date()
            if not lo <= ss.get("look_day", hi) <= hi:
                ss["look_day"] = hi
            d = st.date_input("Day (UTC)", min_value=lo, max_value=hi, key="look_day", **({} if "look_day" in ss else {"value": hi}))
            pinned = ss.get("pinned")
            pinned = last_snapshot(path, run, pinned) if pinned and pinned[:10] == d.isoformat() else None        # always a stored valuation
            try:
                ss["as_of"] = pinned or snapshot_for(path, run, "daily", d.isoformat())
            except SystemExit:
                st.warning("No valuation existed yet on that day.")
        if runs[run]["mode"] in ("paper", "shadow", "live") and st.toggle("Refresh every 30 seconds", key="auto"):
            tick(str(path), run, last)
        st.button("Read the records again", key="refresh")
    with Reader(path, run, ss["as_of"]) as r:
        header(r, db)
        (views.record if view == "Record" else VIEWS[view])(r)


@st.fragment(run_every="30s")
def tick(path: str, run: str, seen: str | None) -> None:
    if last_snapshot(path, run) != seen:
        st.rerun()


def header(r: Reader, db: str) -> None:
    t = parse_iso(r.at)
    live_clock = r.run["mode"] in ("paper", "shadow", "live") and not st.session_state.get("as_of")
    now = datetime.now(UTC).replace(microsecond=0) if live_clock else t
    mk = []
    for m in dict.fromkeys(INSTRUMENTS[x].market for x in r.run["config"]["symbols"]):
        cal = get_calendar(next(INSTRUMENTS[x].calendar for x in r.run["config"]["symbols"] if INSTRUMENTS[x].market == m))
        mk.append(f"{MARKET_LABEL[m]} {'open' if cal.is_open(now) else 'closed'}")
    bad = [f["symbol"] for f in r.feeds if f["status"] in ("STALE", "NO DATA")]
    fresh = "all usable" if not bad else "old or missing: " + ", ".join(bad)
    age = f" ({(now - t).total_seconds() / 60:.0f} min ago)" if live_clock else ""
    kind = "<span class='hl-chip hl-hypothetical'>Comparison run, not your money</span>" if r.run["is_comparison"] else ""
    syn = "<span class='hl-chip hl-pending'>Invented prices</span>" if r.run["synthetic"] else ""
    back = "<span class='hl-chip hl-pending'>Looking back</span>" if st.session_state.get("as_of") else ""
    st.html(f"<div class='hl-strip'><span><span class='hl-chip hl-mode'>{MODE[r.run['mode']]}</span> {syn} {kind} {back} <b>{html.escape(r.run['label'])}</b></span><span><span class='k'>Allocation</span><b>{r.profile_label}</b></span>"
            f"<span><span class='k'>As of</span><b>{when(r.at)}</b>{age} <span class='k'>({r.at[:16].replace('T', ' ')} UTC)</span></span><span><span class='k'>Markets then</span>{' · '.join(mk)}</span><span><span class='k'>Prices</span>{fresh}</span></div>")


main()

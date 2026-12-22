"""The seven views and the record viewer. Every function gets a Reader that already ends at the moment shown."""
from __future__ import annotations

import io
import json
import zipfile
from decimal import Decimal
from typing import Any

import streamlit as st

from ..calendars import get_calendar
from ..config import CATEGORY_LABEL, INSTRUMENTS
from ..reporting.agenda import alerts, upcoming
from ..reporting.briefing import (SKIP_TEXT, activity_section, brief, compare_section, comparisons, cost_section, costs, extension_totals, forecast_section, markdown, metric_text, metrics_section, money_section, next_section, open_section, report,
                                  status_section)
from ..reporting.export import exports
from ..reporting.project import ASSUMPTIONS, project
from ..reporting.read import CATEGORIES, MARKET_LABEL, MARKETS, STATUS_LABEL, Period, Reader, TradeView, list_runs, periods
from ..reporting.story import (SHORT_LABEL, break_even, closed_story, decision_story, denial_story, event_text, exit_reason_text, forecast_line, open_story, reviews_of, sizing_line, sleeve_initial, stop_risk, venue_tz, what_exits,
                               why_holding)
from ..reporting.text import ESTIMATE, HYPOTHETICAL, PENDING, RECORDED, Sentence, exact, pct, price, usd, when
from ..research.metrics import compute, equity_series
from ..util import D, D0, parse_iso
from . import charts
from .ui import chip, goto, legend, metric, section, sentence, sentences, table

PERIODS = {"Today": "today", "Month to date": "mtd", "Year to date": "ytd", "Since the start": "all"}
RUN_NAME = {"cash": "Cash", "passive": "Buy and hold", "policy:fixed": "Always sell on schedule", "policy:always": "Extend every eligible loser", "policy:dynamic_any_pnl": "Winners and losers test", "policy:dynamic": "Automatic extensions"}


def period_picker(r: Reader, key: str, default: str = "Since the start") -> Period:
    label = st.segmented_control("Reporting period", list(PERIODS), default=default, key=key, help="Which days are counted. This is separate from the holding plan of a trade.") or default
    return periods(r.run["started_at"], r.at)[PERIODS[label]]


def trade_label(t: TradeView) -> str:
    return f"{t.short_id} · {t.symbol} · {SHORT_LABEL[t.category]} · {STATUS_LABEL[t.status]}" + (f" · {usd(t.net, True)}" if t.net is not None else "")


# 1 -------------------------------------------------------------------------------------------------------------------------------
def overview(r: Reader) -> None:
    ps = periods(r.run["started_at"], r.at)
    st.header("What happened to my money?", anchor=False)
    p = period_picker(r, "overview_period", "Today")
    word = {"today": f"on {p.start[:10]}", "mtd": "this month", "ytd": "this year", "all": "since the start"}[p.key]
    c, d = st.columns(3), st.columns(3)
    nlv = D(r.now["nlv_usd"]) if r.now else r.initial
    flows = r.money_change(ps["all"])["flows"]
    metric(c[0], "If all were sold now (estimate)", nlv, nlv - r.initial - flows, f"Net liquidation value after selling costs, and its difference from the {usd(r.initial)} at the start. Remainders that are too small to sell count as zero.")
    metric(c[1], f"Total, from {usd(r.initial)}", r.equity, r.money_change(ps["all"])["net"], "Cash plus open positions at the last middle price.")
    metric(c[2], f"Change {word}", r.money_change(p)["net"], signed=True, note="Change of the total from the start of the chosen period (00:00 UTC) to the time shown, without deposits or withdrawals.")
    metric(d[0], f"Realized {word}", r.realized(p), signed=True, note="Finished sales, paid fees and received income. Open positions are left out.")
    held = [t for t in r.real_trades if t.held]
    risk = [x for t in held if (x := stop_risk(t)) is not None]
    if held and len(risk) < len(held):
        d[1].metric("Open risk down to the stops", "no stop set", help="At least one open position has no protective stop, for example in a buy and hold comparison.", border=True)
    else:
        metric(d[1], "Open risk down to the stops", -sum(risk, D0), signed=True, note="Estimated further loss from the total if every protective stop filled at its trigger. A price gap can make it larger.")
    nx = next(iter(x for x in upcoming(r) if x["kind"] in ("scan", "exit review", "hard limit")), None)
    d[2].metric("Next decision", when(nx["at"])[:16] if nx else "none", help=f"{when(nx['at'], venue=nx['tz'])}: {nx['what']}." if nx else "Nothing is scheduled for this run.", border=True)
    legend()
    left, right = st.columns([3, 2], gap="large")
    with left:
        section(r, money_section(r, p), "In words")
        section(r, activity_section(r, p))
        section(r, open_section(r))
        section(r, forecast_section(r, p))
        equity_chart(r, "overview_equity")
        st.subheader("Where could my portfolio be next?", anchor=False)
        projections(r)
    with right:
        section(r, compare_section(r))
        section(r, status_section(r))
        section(r, next_section(r, 5))
    st.subheader("Take it with you", anchor=False)
    downloads(r, ps["all"])


def equity_chart(r: Reader, key: str) -> dict[str, tuple[list[str], list[float]]]:
    st.subheader("Total value over time", anchor=False)
    series: dict[str, tuple[list[str], list[float]]] = {}
    if len(r.portfolio) > 1:
        series["This run"] = ([s["known_at"] for s in r.portfolio], [float(s["equity_usd"]) for s in r.portfolio])
        if st.session_state.get("view") == "Performance and costs":
            series["This run before costs"] = (series["This run"][0], [float(s["gross_equity_usd"]) for s in r.portfolio])
    for c in comparisons(r):
        if c["kind"] in ("passive", "policy:fixed", "policy:always", "policy:dynamic", "policy:dynamic_any_pnl") and (c["kind"] == "passive" or st.session_state.get("view") == "Performance and costs"):
            t, e, _, _ = equity_series(r.c, c["run_id"])
            series[RUN_NAME[c["kind"]]] = (t, e.tolist())
    if not series:
        st.info("There are not enough valuations to draw a line yet.")
        return {}
    same = [k for k, v in series.items() if k != "This run" and "This run" in series and v[1] == series["This run"][1]]
    for k in same:
        series.pop(k)
    charts.lines(series, key, ref=(float(r.initial), f"Cash: {usd(r.initial)}"))
    st.caption("Marked at the last middle price of every valuation, open positions included. The dashed line is what cash would have stayed at. Other lines are separate stored runs, not your money."
               + (" The dotted line adds back the recorded fees, price gaps, slippage and overnight financing." if "This run before costs" in series else "")
               + (f" Identical to this run and therefore not drawn: {', '.join(same)}." if same else ""))
    return series


def projections(r: Reader) -> None:
    px = project(r)
    rows = []
    for x in px:
        rows.append({"By": f"{x['label']}, {when(x['end'])[:16]}", "Downside": x["down"], "Base": x["base"], "Upside": x["up"], "Base, change": x["changes"]["base"]})
    table(rows, money=("Downside", "Base", "Upside"), signed=("Base, change",), key="proj")
    st.html(f"{chip(ESTIMATE)} <span class='hl-ref' style='white-space:normal'>{' '.join(ASSUMPTIONS)}</span>")
    with st.expander("By position and market"):
        k = st.segmented_control("End date", [x["label"] for x in px], default=px[0]["label"], key="proj_end") or px[0]["label"]
        x = next(x for x in px if x["label"] == k)
        table([{"Instrument": y["symbol"], "Trade": (y["trade_id"] or "not owned").rsplit(":", 1)[-1], "Plan": SHORT_LABEL.get(y.get("category", ""), ""), "Forecast move": None if y["predicted"] is None else float(y["predicted"]) * 100,
                "Downside": y["down"], "Base": y["base"], "Upside": y["up"], "How": y["note"]} for y in x["rows"]], signed=("Downside", "Base", "Upside"), fmt={"Forecast move": lambda v: pct(v, 2, True)}, key="proj_rows")


def downloads(r: Reader, p: Period, trades: list[TradeView] | None = None, filters: dict[str, Any] | None = None, key: str = "dl") -> None:
    c = st.columns(4)
    for col, kind in zip(c, ("daily", "monthly", "yearly")):
        col.download_button(f"{kind.capitalize()} report (Markdown)", lambda kind=kind: _report(r, kind), file_name=f"{r.run_id}-{kind}-{r.at[:10]}.md", mime="text/markdown", key=f"{key}_{kind}", width="stretch", on_click="ignore")
    c[3].download_button("All tables (CSV, zipped)" if trades is None else "Filtered tables (CSV, zipped)", lambda: _zip(r, p, trades, filters), file_name=f"{r.run_id}-{r.at[:10]}.zip", mime="application/zip", key=f"{key}_csv", width="stretch",
                         on_click="ignore")


def _report(r: Reader, kind: str) -> str:
    with Reader(r.path, r.run_id, r.at) as x:
        return markdown(x, *report(x, kind))


def _zip(r: Reader, p: Period, trades: list[TradeView] | None, filters: dict[str, Any] | None) -> bytes:
    b = io.BytesIO()
    with Reader(r.path, r.run_id, r.at) as x, zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        ts = None if trades is None else [x.trades[t.id] for t in trades]
        for n, text in exports(x, p, ts, filters).items():
            z.writestr(n, text)
    return b.getvalue()


# 2 -------------------------------------------------------------------------------------------------------------------------------
def books(r: Reader) -> None:
    st.header("Daily, monthly and yearly books", anchor=False)
    st.caption("A book is the holding plan fixed before the trade was opened: short term (days), mid term (about a month) or long term (about a year). Closing early does not move a trade to another book.")
    p = period_picker(r, "books_period")
    every = list(r.trades.values())
    f = st.columns(5)
    cat = f[0].multiselect("Holding plan", [c for c in (*CATEGORIES, "BENCH") if any(t.category == c for t in every)], format_func=lambda c: CATEGORY_LABEL[c], key="f_category", placeholder="All")
    mk = f[1].multiselect("Market", MARKETS, format_func=MARKET_LABEL.get, key="f_market", placeholder="All")
    sy = f[2].multiselect("Instrument", r.run["config"]["symbols"], key="f_symbol", placeholder="All")
    sg = f[3].multiselect("Strategy", sorted({t.strategy for t in every}), key="f_strategy", placeholder="All")
    su = f[4].multiselect("Status", [s for s in STATUS_LABEL if any(t.status == s for t in every)], format_func=STATUS_LABEL.get, key="f_status", placeholder="All")
    flt = {"category": cat, "market": mk, "symbol": sy, "strategy": sg, "status": su}
    chosen = [t for t in every if (not cat or t.category in cat) and (not mk or t.market in mk) and (not sy or t.symbol in sy) and (not sg or t.strategy in sg) and (not su or t.status in su)]
    real = [t for t in chosen if t.status in ("OPEN", "CLOSED")]
    g, full = r.grid(p, real), r.grid(p)
    cards = st.columns(len(g["categories"]))
    for col, c in zip(cards, g["categories"]):
        cells = [g["cells"][(m, c)] for m in MARKETS]
        with col.container(border=True):
            st.markdown(f"**{CATEGORY_LABEL[c]}**")
            st.markdown(f"### {usd(sum((x['net'] for x in cells), D0), True)}")
            n, val = sum(x["open"] for x in cells), sum((x["value"] for x in cells), D0)
            held = f"{n} open, worth {usd(val)}" if n else "Nothing open" + (f", {usd(val)} in remainders too small to sell" if val else "")
            st.caption(f"{held} · {sum(x['opened'] for x in cells)} opened and {sum(x['closed'] for x in cells)} closed in this period")
    st.subheader("Result by market and book", anchor=False)
    clickable_grid(r, g, sy, bool(any(flt.values())))
    st.subheader("Does it add up?", anchor=False)
    grid_table(r, g, full, bool(any(flt.values())))
    st.subheader(f"Trades ({len(chosen)})", anchor=False)
    rows = [{"Trade": t.short_id, "Instrument": t.symbol, "Plan": SHORT_LABEL[t.category], "Strategy": t.strategy, "Status": STATUS_LABEL[t.status], "Opened (UTC)": (t.opened_at or "")[:16].replace("T", " "),
             "Closed (UTC)": (t.closed_at or "")[:16].replace("T", " "), "Exit review (UTC)": (t.active_deadline or "")[:16].replace("T", " "), "In this period": r.period_net(t, p) if t.net is not None else None, "Whole life": t.net,
             "If sold now": t.net_after_exit if t.held else None, "Costs": t.total_cost if t.net is not None else None, "Extended": "yes" if t.extensions else ""} for t in reversed(chosen)]
    sel = table(rows, money=("Costs",), signed=("In this period", "Whole life", "If sold now"), key="books_trades", select=True, height=min(460, 60 + 35 * len(rows)) if rows else None, empty="No trade matches these filters.")
    if sel:
        t = list(reversed(chosen))[sel[0]]
        sentences(r, closed_story(r, t) if t.status == "CLOSED" else open_story(r, t) if t.status == "OPEN" else why_holding(r, t))
        st.button(f"Open details of {t.short_id}", on_click=goto, args=("Trade details",), kwargs={"trade": t.id}, key="books_open")
    elif rows:
        st.caption("Select a row to read its story.")
    downloads(r, p, real if any(flt.values()) else None, {k: v for k, v in flt.items() if v}, key="books")
    skipped(r, p, flt)


FILTERS = ("f_category", "f_market", "f_symbol", "f_strategy", "f_status")


def pick_cell(market: str | None = None, category: str | None = None) -> None:
    """A click in the grid sets the filters; without arguments it clears them. The reporting period is left alone."""
    for k in FILTERS:
        st.session_state[k] = []
    if market and category:
        st.session_state["f_market"], st.session_state["f_category"] = [market], [category]


def clickable_grid(r: Reader, g: dict[str, Any], symbols: list[str], filtered: bool) -> None:
    wait = r.pending_forecasts(symbols or None)
    for m in MARKETS:
        if not any(INSTRUMENTS[s].market == m for s in r.run["config"]["symbols"]):
            continue
        xs = [g["cells"][(m, c)] for c in g["categories"]]
        st.markdown(f"**{MARKET_LABEL[m]}** · {usd(sum((x['net'] for x in xs), D0), True)} in this period, {usd(sum((x['value'] for x in xs), D0))} open value now")
        for col, c, x in zip(st.columns(len(xs)), g["categories"], xs):
            with col.container(border=True):
                st.caption(SHORT_LABEL[c])
                st.button(usd(x["net"], True), key=f"cell_{m}_{c}", on_click=pick_cell, args=(m, c), disabled=not any(t.market == m and t.category == c for t in r.trades.values()), width="stretch",
                          help=f"Show only {MARKET_LABEL[m]}, {SHORT_LABEL[c].lower()}. Exact: {exact(x['net'])}.")
                n = wait[(m, c)]
                st.caption(f"{x['open']} open, {x['closed']} closed  \n{usd(x['committed'])} committed  \n{n} forecast{'' if n == 1 else 's'} pending  \n" + (f"Next deadline {when(x['next'])[:16]}" if x["next"] else "No deadline"))
    if filtered:
        st.button("Show all markets and plans", on_click=pick_cell, key="cell_all")
    st.caption("Click an amount to see only those trades. Committed is what the open quantity cost at entry; for a currency pair it is the size of the position, because no money is spent to open one.")


def grid_table(r: Reader, g: dict[str, Any], full: dict[str, Any], filtered: bool) -> None:
    cats = g["categories"]
    td = "style='text-align:right; padding:.4rem .7rem; font-variant-numeric:tabular-nums; border-top:1px solid rgba(128,128,128,.3)'"
    th = "style='text-align:right; padding:.4rem .7rem; font-weight:600'"
    out = [f"<div style='overflow-x:auto'><table style='width:100%; min-width:36rem; border-collapse:collapse; font-size:.92rem'><tr><th style='text-align:left; padding:.4rem .7rem'></th>{''.join(f'<th {th}>{SHORT_LABEL[c]}</th>' for c in cats)}<th {th}>Total result</th><th {th}>Open value</th></tr>"]
    left = td.replace("right", "left", 1)

    def row(name: str, cells: list[str], bold: bool = False) -> None:
        w = "font-weight:600;" if bold else ""
        out.append(f"<tr style='{w}'><td {left}>{name}</td>" + "".join(f"<td {td}>{c}</td>" for c in cells) + "</tr>")
    row("All trades shown", [usd(sum((g["cells"][(m, c)]["net"] for m in MARKETS), D0), True) for c in cats] + [usd(g["trade_net"], True), usd(g["trade_value"])], True)
    if filtered:
        row("Trades hidden by the filters", [""] * len(cats) + [usd(full["trade_net"] - g["trade_net"], True), usd(full["trade_value"] - g["trade_value"])])
    row("Cash not in any trade", [""] * len(cats) + [usd(full["unassigned_net"], True), usd(full["cash"])])
    row("Whole portfolio", [""] * len(cats) + [usd(full["change"], True), usd(full["equity"])], True)
    st.html("".join(out) + "</table></div>")
    st.caption("The left columns are the result in the reporting period. The last column adds up to the total value of the portfolio. A currency position shows only its gain or loss as value, because no money is spent to open it.")


def skipped(r: Reader, p: Period, flt: dict[str, list[str]]) -> None:
    st.subheader("Opportunities the bot passed on", anchor=False)
    rows = [d for d in r.feed(p.start) if d["action"] == "SKIP" and (not flt["category"] or d["category"] in flt["category"]) and (not flt["symbol"] or d["symbol"] in flt["symbol"])
            and (not flt["market"] or INSTRUMENTS[d["symbol"]].market in flt["market"])]
    by: dict[str, list[int]] = {}
    for d in rows:
        by.setdefault(d["reason_code"], [0])[0] += d["times"]
    if not rows:
        st.info("None in this period.")
        return
    why = st.multiselect("Reason", sorted(by, key=lambda k: -by[k][0]), format_func=lambda k: f"{SKIP_TEXT.get(k, k)} ({by[k][0]})", key="skip_reason", placeholder="All reasons")
    rows = [d for d in rows if not why or d["reason_code"] in why][:400]
    sel = table([{"Last seen": when(d["known_at"]), "Times": d["times"], "Instrument": d["symbol"], "Plan": SHORT_LABEL.get(d["category"] or "", ""), "Strategy": d["strategy"] or "", "Reason": d["reason"]} for d in rows], key="skips", select=True, height=300)
    st.caption("Repeated identical answers are one line with a count. Every single check stays in the audit table and in the CSV export.")
    if sel:
        d = r.docs("SELECT * FROM decisions WHERE decision_id=?", rows[sel[0]]["decision_id"])[0]
        sentences(r, decision_story(d))
        f = forecast_line(r, r.forecast(d["forecast_id"]))
        if f:
            sentences(r, [f])


# 3 -------------------------------------------------------------------------------------------------------------------------------
def trade(r: Reader) -> None:
    st.header("Trade details", anchor=False)
    ts = list(reversed(r.trades.values()))
    if not ts:
        st.info("This run has not planned any trade up to the time shown.")
        return
    ids = [t.id for t in ts]
    if st.session_state.get("trade") not in ids:
        st.session_state["trade"] = next((t.id for t in ts if t.held), ids[0])
    t = r.trades[st.selectbox("Trade", ids, format_func=lambda i: trade_label(r.trades[i]), key="trade")]
    c = st.columns(4)
    if t.status in ("OPEN", "CLOSED"):
        metric(c[0], "Result of the whole trade", t.net, signed=True, note="All booked costs included, open quantity at the middle price.")
        if t.held:
            metric(c[1], "If sold now", t.net_after_exit, signed=True, note="Estimate after selling costs.")
            be = break_even(r, t)
            c[2].metric("Break-even price", price(be), help="Estimated selling price at which the whole trade ends at zero after all costs.", border=True)
            c[3].metric("Price at the last valuation", price(t.mark), help=when(t.marked_at), border=True)
        else:
            metric(c[1], "Price movement alone", t.price_result, signed=True, note="Between middle prices, before every cost.")
            metric(c[2], "Costs", t.total_cost, note="Fees, spread, slippage and financing paid.")
            c[3].metric("Held for", f"{t.held_days(r.at):.1f} days", help=f"Original plan: until {when(t.original_deadline)}", border=True)
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("The story", anchor=False)
        told = closed_story(r, t) if t.status == "CLOSED" else open_story(r, t) if t.held else []
        sentences(r, [x for x in told if not x.code.startswith("FORECAST_")])      # the forecast has its own section below
        sentences(r, [sizing_line(r, t)])
        why = why_holding(r, t)
        if why:
            st.subheader("Why am I still holding this?", anchor=False)
            sentences(r, why)
        w = what_exits(r, t)
        if w:
            st.subheader("What would make it exit?", anchor=False)
            sentences(r, w)
        st.subheader("What did the forecast say?", anchor=False)
        fs = [forecast_line(r, r.forecast(t.doc.get("forecast_id")))]
        sentences(r, fs) if fs[0] else st.caption("No forecast is linked to this trade.")
    with right:
        st.subheader("Plan", anchor=False)
        tz = venue_tz(t.symbol)
        rows = [("Holding plan", CATEGORY_LABEL[t.category]), ("Strategy", f"{t.strategy} ({t.strategy_version})"), ("Direction", "Bought, gains when the price rises" if t.direction > 0 else "Sold short, gains when the price falls"),
                ("Allocation", f"{t.sleeve_id}, started with {usd(sleeve_initial(r, t))}"), ("Average entry price", price(t.entry_price)), ("Average exit price", price(t.exit_price)), ("Protective stop", price(t.doc.get("stop_price"))),
                ("Calendar target", t.nominal_target or "set at the first fill"), ("Original exit review", when(t.original_deadline, venue=tz)), ("Current exit review", when(t.active_deadline, venue=tz)),
                ("Hard limit", when(t.hard_limit, venue=tz)), ("Extended", "once" if t.extensions else "no"), ("Overdue since", when(t.overdue_since) if t.overdue_since else "no")]
        st.html("<table style='width:100%; font-size:.9rem; border-collapse:collapse'>" + "".join(f"<tr><td style='opacity:.7; padding:.25rem .5rem .25rem 0; vertical-align:top'>{k}</td><td style='padding:.25rem 0'>{v}</td></tr>" for k, v in rows) + "</table>")
    path = [(m["known_at"], float(m["mark"])) for m in r.marks.get(t.id, []) if D(m["qty"]) != 0 and D(m["mark"]) != 0]
    if path:
        st.subheader("Price while held", anchor=False)
        lv = [("Entry", float(t.entry_price), "soft")] if t.entry_price else []
        if t.doc.get("stop_price"):
            lv.append(("Protective stop", float(D(t.stop_price)), "red"))
        ev = [(e["known_at"], float(D(e["payload"]["price"])), event_text(e)) for e in t.events if e["event"] == "FILL"]
        charts.price_path([x[0] for x in path], [x[1] for x in path], lv, ev, "trade_price")
        st.caption(f"Middle price at each stored valuation, in {INSTRUMENTS[t.symbol].quote}. Circles are fills.")
    if t.status in ("OPEN", "CLOSED") and t.net is not None:
        st.subheader("From price movement to result", anchor=False)
        k = t.costs
        parts = [("Price movement", t.price_result), ("Fees", -k["fees"]), ("Buying and selling price gap", -k["spread"]), ("Slippage", -k["slippage"])] + ([("Overnight financing", k["financing"])] if k["financing"] else []) + \
            ([("Dividends", k["dividends"])] if k["dividends"] else []) + [("Result", t.net)]
        charts.bars([a for a, _ in parts], [float(b) for _, b in parts], "trade_costs", texts=[usd(b, True) for _, b in parts])
        st.caption("The price gap and slippage are already inside the fill prices. They are shown to explain the result, not charged a second time.")
    st.subheader("Timeline", anchor=False)
    table([{"Time": when(e["known_at"]), "UTC": e["known_at"], "What happened": event_text(e)} for e in t.events], key="trade_events")
    for v in reviews_of(r, t):
        st.subheader(f"Exit review on {v['known_at'][:10]}", anchor=False)
        review_detail(r, v)
    with st.expander("Money trail: every cash movement of this trade"):
        table([{"UTC": x["known_at"], "What": x["kind"].replace("_", " "), "Amount": x["amount"], "Currency": x["asset"], "State": x["bucket"], "In dollars": D(x["amount"]) * D(x["usd_rate"]), "Rate source": x["rate_source"], "Record": x["event_id"]}
               for x in r.docs("SELECT * FROM cash_entries WHERE run_id=? AND trade_id=? ORDER BY rowid", r.run_id, t.id)], signed=("In dollars",), key="trail")
    with st.expander("Orders and fills"):
        table([{"Order": o["order_id"].rsplit(":", 1)[-1], "Purpose": o["purpose"], "Side": o["doc"]["side"], "Quantity": o["doc"]["qty"], "Filled": o["doc"]["filled_qty"], "State": o["state"], "Limit": o["doc"].get("limit_price") or o["doc"].get("price_bound"), "Client id": o["client_order_id"],
                "Updated (UTC)": o["doc"]["updated_at"]} for o in r.orders if o["trade_id"] == t.id], key="orders")
    with st.expander("Decision record at entry"):
        d = r.docs("SELECT * FROM decisions WHERE decision_id=?", t.decision_id)
        if d:
            sentences(r, decision_story(d[0]))
            st.json(d[0]["detail"], expanded=False)
        for i, x in enumerate(r.decisions(t.id, limit=200)):
            if i < 40:
                st.html(sentence(r, Sentence(f"{when(x['known_at'])}: {x['reason']}", RECORDED, (("decision", x["decision_id"]),))))


# 4 -------------------------------------------------------------------------------------------------------------------------------
OUTCOME = {"approved": "Extended", "denied": "Refused by the estimate", "ineligible": "Not a losing trade in the right direction", "blocked": "Blocked by a safety rule"}


def extension(r: Reader) -> None:
    st.header("Extension review", anchor=False)
    st.caption("When a planned exit date arrives and the trade is losing after fees although the price moved the right way, the bot may wait once more. It must expect to gain more than its own past mistakes and a minimum of one cent.")
    x, rv = extension_totals(r), r.reviews
    early = sum(1 for t in r.real_trades for e in t.events if e["event"] == "EXIT_REQUESTED" and e["payload"].get("early")) + sum(1 for t in r.real_trades if t.status == "CLOSED" and t.exit_reason in ("PROTECTIVE_STOP", "TARGET_REACHED"))
    c = st.columns(4)
    c[0].metric("Exit reviews", len(rv), help=f"{early} trades left earlier through a stop, a target or a broken reason and never reached a review.", border=True)
    c[1].metric("Losing, right direction", x["eligible"], help="Trades that were losing after costs at the planned exit date although the price had moved the predicted way. Only these may be extended.", border=True)
    c[2].metric("Extended", x["approved"], border=True)
    metric(c[3], "Extensions added so far", x["approved_diff"] if x["approved_scored"] else None, signed=True, note="Compared with the hypothetical sale at the original date, over finished extensions.")
    fixed = next((k for k in comparisons(r) if k["kind"] in ("policy:fixed", "policy:dynamic") and k["comparable"]), None)
    if fixed:
        d = r.equity - fixed["equity"]
        nm = "a bot that always sells on schedule" if fixed["kind"] == "policy:fixed" else "the bot with automatic extensions"
        sentences(r, [Sentence(f"Whole portfolio: this run is {usd(abs(d))} {'ahead of' if d > 0 else 'behind'} {nm}." if d else f"Whole portfolio: this run ended exactly like {nm}.", HYPOTHETICAL, (("run", fixed["run_id"]),))])
    if not rv:
        st.info("No planned exit date has been reached yet.")
        return
    el = [v for v in rv if v["eligible"] and v["scored"] and v["detail"].get("conservative_usd") is not None]
    if el:
        st.subheader("Expected to help then, actually helped later", anchor=False)
        charts.expected_actual([(f"{v['trade_id'].rsplit(':', 1)[-1]} {v['symbol']} ({OUTCOME[v['outcome']].lower()})", float(v["detail"]["conservative_usd"]), float(v["scored"]["extension_minus_exit_usd"])) for v in el[-14:]], "ext_dots")
        st.caption("Dollars gained or lost by waiting instead of selling at the original date. For refused extensions the orange point is hypothetical: the trade was sold.")
    o = st.segmented_control("Show", ["All", *(OUTCOME[k] for k in OUTCOME if any(v["outcome"] == k for v in rv))], default="All", key="ext_filter") or "All"
    rows = [v for v in reversed(rv) if o == "All" or OUTCOME[v["outcome"]] == o]
    sel = table([{"Date": v["known_at"][:10], "Trade": v["trade_id"].rsplit(":", 1)[-1], "Instrument": v["symbol"], "Plan": SHORT_LABEL[v["category"]], "Decision": OUTCOME[v["outcome"]], "Sell now": D(v["detail"]["exit_now"]["lifetime_usd"]),
                  "Expected if held": D(v["detail"]["hold"]["lifetime_usd"]) if v["detail"].get("hold") else None, "After deduction": D(v["detail"]["conservative_usd"]) if v["detail"].get("conservative_usd") is not None else None,
                  "Waiting really added": D(v["scored"]["extension_minus_exit_usd"]) if v["scored"] else None, "Comparison": "finished" if v["scored"] else "pending" if v["eligible"] else "not made"} for v in rows],
                signed=("Sell now", "Expected if held", "After deduction", "Waiting really added"), key="ext_table", select=True, height=min(420, 60 + 35 * len(rows)))
    v = rows[sel[0]] if sel else next((k for k in rows if k["eligible"]), rows[0])
    st.subheader(f"{v['symbol']} {v['trade_id'].rsplit(':', 1)[-1]}, {v['known_at'][:10]}", anchor=False)
    review_detail(r, v)
    st.button("Open this trade", on_click=goto, args=("Trade details",), kwargs={"trade": v["trade_id"]}, key="ext_open")


def missed_while_waiting(r: Reader, v: dict[str, Any]) -> Sentence:
    """New trades the ledger records as refused for lack of free money while this position was kept past its date."""
    t = r.trades[v["trade_id"]]
    end = t.closed_at or r.at
    x = r.q("SELECT decision_id FROM decisions WHERE run_id=? AND action='SKIP' AND reason_code='CAPITAL_OCCUPIED' AND known_at>? AND known_at<=? AND (sleeve_id=? OR sleeve_id IS NULL) ORDER BY known_at", r.run_id, v["known_at"], end, t.doc["sleeve_id"])
    if not x:
        return Sentence("No other trade was refused for lack of money while this one waited.", RECORDED, (("trade", t.id),), {"missed": 0})
    return Sentence(f"While this one waited, {len(x)} other trade{' was' if len(x) == 1 else 's were'} refused because the money was in use.", RECORDED, tuple(("decision", k["decision_id"]) for k in x[:5]), {"missed": len(x)})


def review_detail(r: Reader, v: dict[str, Any]) -> None:
    d, h, s = v["detail"], v["detail"].get("hold"), v["scored"]
    ref = (("extension review", v["review_id"]),)
    left, right = st.columns(2, gap="large")
    with left:
        st.html(f"<b>Sell now or hold?</b> {chip(ESTIMATE)}")
        rows = [("Later date compared", f"{when(d['revised_deadline'], venue=venue_tz(v['symbol']))}"), ("Extra time", f"{d['extra_days']:.1f} days")] if d.get("revised_deadline") else []
        rows += [("Result if sold now", usd(d["exit_now"]["lifetime_usd"], True)), ("Expected result if held", usd(h["lifetime_usd"], True) if h else "no usable forecast")]
        if h:
            rows += [("Difference from waiting", usd(d["incremental_usd"], True))]
        if d.get("uncertainty_usd") is not None:
            rows += [("Deduction for past forecast errors", "-" + usd(d["uncertainty_usd"])), ("Left after the deduction", usd(d["conservative_usd"], True))]
        rows += [("Needed at least", usd(d["hurdle_usd"])), ("Break-even price", price(d["break_even_price"])), ("Past errors used", f"{d['errors']['count']} (needs {d['errors']['required']})" if d.get("errors") else "none")]
        st.html("<table style='width:100%; font-size:.9rem'>" + "".join(f"<tr><td style='padding:.2rem 0'>{a}</td><td style='text-align:right; font-variant-numeric:tabular-nums'>{b}</td></tr>" for a, b in rows) + "</table>")
        sentences(r, [Sentence(f"{OUTCOME[v['outcome']]}: {v['reason']}", RECORDED, ref), Sentence(f"Why it was losing or not: {d['loss_kind']}.", RECORDED, ref)])
        bad = [k for k, x in d["guards"].items() if x == "fail"]
        if d["guards"] and not bad:
            sentences(r, [Sentence(f"All {len(d['guards'])} safety rules allowed it, for example a fresh price, an intact reason for the trade and no earlier extension.", RECORDED, ref)])
        if bad:
            sentences(r, [Sentence(f"Safety rules that said no: {', '.join(bad).lower().replace('_', ' ')}.", RECORDED, ref)])
    with right:
        st.html(f"<b>What happened later</b> {chip(HYPOTHETICAL) if s else chip(PENDING) if v['eligible'] else ''}")
        if s:
            a, b = D(s["exit_on_schedule_net_usd"]), D(s["extended_net_usd"])
            took = s["chosen"] == "EXTEND"
            rows = [("Sold at the original date" + ("" if took else " (what the bot did)"), usd(a, True)), ("Waited for the later date" + (" (what the bot did)" if took else ""), usd(b, True)), ("Waiting added", usd(s["extension_minus_exit_usd"], True)),
                    ("Extra time", f"{s['extra_seconds'] / 86400:.1f} days"), ("Extra fall on the way", usd(s["extra_drawdown_usd"]))]
            st.html("<table style='width:100%; font-size:.9rem'>" + "".join(f"<tr><td style='padding:.2rem 0'>{x}</td><td style='text-align:right; font-variant-numeric:tabular-nums'>{y}</td></tr>" for x, y in rows) + "</table>")
            st.caption(f"The choice that was not taken is hypothetical. {s['assumptions']} Its ending: {s['alternative_ended_by']}.")
            if took:
                sentences(r, [missed_while_waiting(r, v)])
        elif not v["eligible"]:
            st.write("No comparison is made here. Waiting was not an option at this review" + (", because a safety rule forbade it." if v["outcome"] == "blocked" else ". Only trades that lose after costs although the price moved the predicted way may wait."))
        else:
            st.write("Pending. The later date has not been reached, so nobody knows yet whether waiting was better.")


# 5 -------------------------------------------------------------------------------------------------------------------------------
HZ = {"SESSION_1": "Next session", "MONTH_1": "One month", "YEAR_1": "One year", "DIAG_5BAR": "Five 30 minute bars (diagnostic)", "CONT_SESSION_1": "One more session (extension)", "CONT_DAY_7": "Seven more days (extension)",
      "CONT_MONTH_1": "One more month (extension)"}
MODEL = {"ridge": "Bot's model", "zero": "No change (baseline)"}


def forecasts(r: Reader) -> None:
    st.header("Forecast history and projections", anchor=False)
    st.caption(f"Everything on this page is what was known on {when(r.at)}. Use 'Look back in time' in the side bar to see an earlier day exactly as it looked.")
    c = st.columns(3)
    sym = c[0].selectbox("Instrument", r.run["config"]["symbols"], key="fc_symbol")
    if "fc_horizon" not in st.session_state:
        st.session_state["fc_horizon"] = next((h for h in HZ if r.forecasts(sym, h, "ridge")), "SESSION_1")
    hz = c[1].selectbox("Horizon", list(HZ), format_func=HZ.get, key="fc_horizon")
    md = c[2].selectbox("Model", list(MODEL), format_func=MODEL.get, key="fc_model")
    fs = r.forecasts(sym, hz, md)
    if not fs:
        st.info("No forecast of this kind is stored up to the time shown.")
    else:
        issued = [f for f in fs if f["status"] == "ISSUED"]
        sentences(r, [forecast_line(r, r.forecast((issued or fs)[-1]["forecast_id"]))])
        done = [f for f in issued if f["score_status"] == "SCORED"]
        if done:
            pts = done[-260:]
            charts.lines({"Price": ([f["matures_at"] for f in pts], [float(f["observed_price"]) for f in pts]), "Forecast target": ([f["matures_at"] for f in pts], [float(f["target_price"]) for f in pts])}, "fc_chart")
            st.caption(f"Each point is one forecast on the day it was due: what it had said and what the price was. In {INSTRUMENTS[sym].quote}." + (f" The latest {len(pts)} of {len(done)}." if len(pts) < len(done) else ""))
        n = {"Issued": len(issued), "Declined, not enough information": len(fs) - len(issued), "Reached their date": len(done), "Pending": sum(1 for f in issued if f["score_status"] is None), "No price at the due time": sum(1 for f in issued if f["score_status"] == "MISSING")}
        st.write(" · ".join(f"{k}: **{v}**" for k, v in n.items()))
        with st.expander(f"Every forecast of this kind ({len(fs)})"):
            zero, lp = {(f["issued_at"], f["matures_at"]): f["abs_error"] for f in r.forecasts(sym, hz, "zero")}, r.last_price(sym)
            hundred = lambda v: float(v) * 100 if v is not None else None       # noqa: E731
            so_far = lambda f: hundred(lp[0] / D(f["reference_price"]) - 1) if lp and f["status"] == "ISSUED" and f["score_status"] is None and D(f["reference_price"] or 0) else None      # noqa: E731
            table([{"Issued (UTC)": f["issued_at"][:16], "Due (UTC)": f["matures_at"][:16], "From": f["reference_price"], "Target": f["target_price"], "Forecast": hundred(f["predicted_return"]), "Actual": hundred(f["actual_return"]), "So far, not final": so_far(f),
                    "Miss": hundred(f["abs_error"]), "No change miss": hundred(zero.get((f["issued_at"], f["matures_at"]))),
                    "Direction": {1: "right", 0: "wrong"}.get(f["direction_correct"], "not scored"), "State": "declined" if f["status"] != "ISSUED" else (f["score_status"] or "pending").lower(), "Kind": f["kind"], "Record": f["forecast_id"]} for f in reversed(fs)][:1500],
                  fmt={"Forecast": lambda v: pct(v, 2, True), "Actual": lambda v: pct(v, 2, True), "So far, not final": lambda v: pct(v, 2, True), "Miss": lambda v: pct(v), "No change miss": lambda v: pct(v)}, key="fc_table", height=360)
    st.subheader("Is the model better than assuming no change?", anchor=False)
    st.caption("Both models are scored on exactly the same forecasts. A smaller average miss is better. Forecasts whose time spans overlap are not independent, so 'Independent' is the honest sample size.")
    table(evidence(r), fmt={"Model miss": lambda v: pct(v), "No change miss": lambda v: pct(v), "Direction right": lambda v: pct(v, 0)}, key="fc_evidence", empty="No forecast has reached its date yet.")
    st.subheader("Where could my portfolio be next?", anchor=False)
    projections(r)


def evidence(r: Reader) -> list[dict[str, Any]]:
    q = r.q("SELECT f.symbol, f.horizon, f.model, f.issued_at, f.matures_at, s.abs_error, s.direction_correct FROM forecasts f JOIN forecast_scores s USING(forecast_id) WHERE f.book_id=? AND f.issued_at>=? AND s.status='SCORED' "
            "ORDER BY f.issued_at", r.run["book_id"], r.run["started_at"])
    g: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for x in q:
        g.setdefault((x["horizon"], x["symbol"]), {}).setdefault(x["model"], {})[x["issued_at"]] = x
    out = []
    for h in HZ:
        for s in r.run["config"]["symbols"]:
            m = g.get((h, s))
            if not m or "ridge" not in m or "zero" not in m:
                continue
            both = [t for t in m["ridge"] if t in m["zero"]]
            a, b = (100 * sum(float(m[k][t]["abs_error"]) for t in both) / len(both) for k in ("ridge", "zero"))
            d = [m["ridge"][t]["direction_correct"] for t in both if m["ridge"][t]["direction_correct"] is not None]
            n, last = 0, ""
            for t in both:
                if t >= last:
                    n, last = n + 1, m["ridge"][t]["matures_at"]
            out.append({"Horizon": HZ[h], "Instrument": s, "Forecasts scored": len(both), "Model miss": a, "No change miss": b, "Smaller miss": "the same" if pct(a) == pct(b) else "model" if a < b else "no change", "Direction right": 100 * sum(d) / len(d) if d else None, "Independent": n,
                        "Evidence": "too little" if n < 30 else "limited" if n < 250 else "moderate"})
    return out


# 6 -------------------------------------------------------------------------------------------------------------------------------
def performance(r: Reader) -> None:
    st.header("Performance and costs", anchor=False)
    ps = periods(r.run["started_at"], r.at)
    section(r, compare_section(r))
    series = equity_chart(r, "perf_equity")
    if series:
        st.subheader("Fall from the highest value so far", anchor=False)
        dd = {}
        for k, (x, y) in series.items():
            if k in ("This run", "Buy and hold"):
                hi, out = float(r.initial), []
                for v in y:
                    hi = max(hi, v)
                    out.append(100 * (v / hi - 1))
                dd[k] = (x, out)
        charts.lines(dd, "perf_dd", height=240, percent=True)
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Which holding plan earned or lost it?", anchor=False)
        g = r.grid(ps["all"])
        by = [(SHORT_LABEL[c], sum((g["cells"][(m, c)]["net"] for m in MARKETS), D0)) for c in g["categories"]]
        charts.bars([a for a, _ in by], [float(b) for _, b in by], "perf_cat", texts=[usd(b, True) for _, b in by])
        section(r, cost_section(r, ps["all"]))
    with right:
        st.subheader("From price moves to the result", anchor=False)
        c = costs(r)
        gross = sum((t.price_result or D0 for t in r.real_trades), D0)
        parts = [("Price moves alone", gross), ("Fees", -c["fees"]), ("Price gap (spread)", -c["spread"]), ("Slippage", -c["slippage"]), ("Overnight financing", c["financing"]), ("Dividends", c["dividends"]), ("Result", g["trade_net"])]
        charts.bars([a for a, _ in parts], [float(b) for _, b in parts], "perf_costs", texts=[usd(b, True) for _, b in parts])
        rows = []
        for k in g["categories"]:
            x = costs(r, [t for t in r.real_trades if t.category == k])
            rows.append({"Plan": SHORT_LABEL[k], "Fees": x["fees"], "Spread": x["spread"], "Slippage": x["slippage"], "Financing": x["financing"], "All costs": x["total"]})
        table(rows, money=("Fees", "Spread", "Slippage", "All costs"), signed=("Financing",), key="perf_cost_table")
    m = metrics_section(r)
    section(r, m)
    st.subheader("Other ways to split the money", anchor=False)
    st.caption("Separate runs with their own ledgers. They answer different questions and are never added together.")
    rows = []
    for x in list_runs(r.path):
        if not x["is_comparison"] and x["mode"] == r.run["mode"] and x["last"] and x["started_at"] == r.run["started_at"]:
            with Reader(r.path, x["run_id"], r.at) as o:
                if o.now:
                    k = compute(o.c, o.run_id)
                    rows.append({"Run": o.run["label"], "Started with": o.initial, "Total": o.equity, "Change": o.equity - o.initial, "Return": k["net_pct"], "If sold now": D(o.now["nlv_usd"]), "Largest fall": k["max_drawdown_pct"], "Closed trades": k["closed_trades"], "This run": "yes" if o.run_id == r.run_id else ""})
    table(rows, money=("Started with", "Total", "If sold now"), signed=("Change",), fmt={"Return": lambda v: pct(v, 2, True), "Largest fall": lambda v: pct(v)}, key="perf_profiles")


# 7 -------------------------------------------------------------------------------------------------------------------------------
ICON = {"critical": "⛔ Critical", "warning": "⚠️ Warning", "info": "ℹ️ For information"}


def operations(r: Reader) -> None:
    st.header("Calendar and operations", anchor=False)
    al = alerts(r)
    st.subheader("Needs attention", anchor=False)
    if not al:
        st.success("Nothing needs your attention.")
    for a in sorted(al, key=lambda a: list(ICON).index(a["state"])):
        where = f" · <b>{a['symbol']}{' trade ' + a['trade_id'].rsplit(':', 1)[-1] if a['trade_id'] else ''}</b>" if a["symbol"] else ""
        st.html(f"<div class='hl-alert hl-{a['state']}'><b>{ICON[a['state']]}</b>{where}{sentence(r, Sentence(a['what'], RECORDED, (a['ref'],)))}<div class='hl-s'><b>What the bot does:</b> {a['action']}<br><b>What clears it:</b> {a['resume']}<br>"
                f"<span class='hl-ref' style='margin:0'>Since {when(a['since'])}</span></div></div>")
    st.subheader("Upcoming dates", anchor=False)
    c = st.columns(2)
    days = {"30 days": 30, "90 days": 90, "13 months": 400}[c[0].segmented_control("Look ahead", ["30 days", "90 days", "13 months"], default="90 days", key="ops_days") or "90 days"]
    up = upcoming(r, days)
    kinds = sorted({u["kind"] for u in up})
    pick = c[1].multiselect("Kind", kinds, key="ops_kind", placeholder="All")
    table([{"When": when(u["at"], venue=u["tz"]) if u["kind"] != "holiday" else u["at"][:10], "UTC": u["at"], "Kind": u["kind"], "What": u["what"], "Instrument": u["symbol"] or ""} for u in up if not pick or u["kind"] in pick], key="ops_up", empty="Nothing is scheduled.")
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Prices", anchor=False)
        table([{"Instrument": f["symbol"], "State": f["status"].capitalize(), "Last price at": when(f["quote_at"]) if f["quote_at"] else "never", "Age": f"{f['age_s'] / 60:.0f} min" if f["age_s"] is not None else "", "Source": f["source"] or ""} for f in r.feeds], key="ops_feeds")
        st.caption("A closed market is normal. Stale means the market is open but the price is older than the limit, so the bot does not trade on it.")
        st.subheader("Orders still working", anchor=False)
        table([{"Trade": o["trade_id"].rsplit(":", 1)[-1], "Instrument": o["symbol"], "Purpose": o["purpose"], "State": o["state"], "Filled": f"{o['doc']['filled_qty']} of {o['doc']['qty']}", "Updated": when(o["doc"]["updated_at"])} for o in r.working_orders], key="ops_orders", empty="None.")
    with right:
        st.subheader("Allocations", anchor=False)
        table([{"Allocation": s["name"], "Started with": D(s["initial_usd"]), "Now": D(r.by_sleeve[s["sleeve_id"]]["equity_usd"]), "Cash": D(r.by_sleeve[s["sleeve_id"]]["cash_usd"]), "Reserved": D(r.by_sleeve[s["sleeve_id"]]["reserved_usd"]), "Exposure": D(r.by_sleeve[s["sleeve_id"]]["exposure_usd"]),
                "Limit": D(s["cap_usd"])} for s in r.sleeves if s["sleeve_id"] in r.by_sleeve], money=("Started with", "Now", "Cash", "Reserved", "Exposure", "Limit"), key="ops_alloc")
        cur = (r.now or {}).get("detail", {}).get("currency_net_usd")
        if cur:
            st.subheader("Exposure by currency", anchor=False)
            table([{"Currency": k, "Net, in dollars": D(v)} for k, v in sorted(cur.items())], signed=("Net, in dollars",), key="ops_ccy")
            st.caption("Net amounts per currency. Each currency pair counts once on both of its sides, so nothing is counted twice.")
    st.subheader("Ledger checks", anchor=False)
    q = r.docs("SELECT * FROM reconciliations WHERE run_id=? ORDER BY seq DESC LIMIT 15", r.run_id)
    ok = r.q("SELECT status, COUNT(*) n FROM reconciliations WHERE run_id=? GROUP BY 1", r.run_id)
    st.write(" · ".join(f"{x['status']}: **{x['n']}**" for x in ok) or "No check has run yet.")
    with st.expander("Latest checks"):
        table([{"When": when(x["known_at"]), "Scope": x["scope"], "Result": x["status"], "Detail": json.dumps(x["detail"])[:300]} for x in q], key="ops_rec")
    with st.expander("History of problems, resolved ones included"):
        table([{"When": when(x["known_at"]), "State": x["status"].lower(), "Kind": x["kind"], "Instrument": x["symbol"] or "", "What": x["message"], "What the bot did": x["action"], "What cleared it": x["resume"]}
               for x in r.docs("SELECT * FROM incidents WHERE run_id=? ORDER BY seq DESC LIMIT 200", r.run_id)], key="ops_inc", empty="None.")
    with st.expander("Data and assumptions behind this run"):
        table([{"Instrument": k, "Source": v.get("source") or "UNAVAILABLE: " + str(v.get("unavailable")), "Prices": "invented" if v.get("synthetic") else "genuine" if v.get("source") else "", "Bars": v.get("bars"), "First": (v.get("first") or "")[:10], "Last": (v.get("last") or "")[:10], "Fingerprint": v.get("fingerprint", "")}
               for k, v in r.run["data_manifest"].items() if isinstance(v, dict)], key="ops_data")
        st.json(r.run["assumptions"], expanded=True)


# record viewer ---------------------------------------------------------------------------------------------------------------------
TABLES = {"run": ("main.runs", "run_id"), "snapshot": ("snapshots", "snapshot_id"), "decision": ("decisions", "decision_id"), "forecast": ("forecasts", "forecast_id"), "extension review": ("extension_reviews", "review_id"),
          "extension outcome": ("extension_outcomes", "review_id"), "incident": ("incidents", "incident_id"), "reconciliation": ("reconciliations", "seq"), "order": ("orders", "order_id"), "forecast book": ("main.forecast_books", "book_id")}


def record(r: Reader) -> None:
    kind, rid = st.session_state.get("rec_kind", ""), st.session_state.get("rec_id", "")
    st.header(f"Record: {kind}", anchor=False)
    st.button("Back to the overview", on_click=goto, args=("Overview",), key="rec_back")
    if kind not in TABLES:
        st.error("Unknown kind of record.")
        return
    tb, col = TABLES[kind]
    if kind in ("order", "decision", "snapshot", "incident", "reconciliation", "extension review", "extension outcome", "run"):
        owner = r.docs(f"SELECT * FROM {tb} WHERE {col}=? AND run_id=?" if kind != "run" else f"SELECT * FROM {tb} WHERE {col}=?", *([rid] if kind == "run" else [rid, r.run_id]))
        if not owner and kind == "snapshot":
            owner = r.docs(f"SELECT * FROM {tb} WHERE {col}=?", rid)
    else:
        owner = r.docs(f"SELECT * FROM {tb} WHERE {col}=?", rid)
    if not owner:
        st.warning("This record does not exist, or it was not known yet at the time shown.")
        return
    st.caption(f"`{rid}`. Stored once and never changed. Times are UTC.")
    if kind == "decision":
        sentences(r, decision_story(owner[0]))
    if kind == "forecast":
        sentences(r, [forecast_line(r, r.forecast(rid))])
        sc = r.docs("SELECT * FROM forecast_scores WHERE forecast_id=? ORDER BY version", rid)
        if sc:
            st.write("Scores, one row per data version:")
            table([{k: v for k, v in s.items() if k not in ("rowid", "detail")} for s in sc], key="rec_scores")
    for o in owner:
        st.json({k: v for k, v in o.items() if k != "rowid"}, expanded=2)


_ = (CATEGORIES, Decimal, brief, denial_story, exit_reason_text, metric_text, parse_iso, get_calendar)

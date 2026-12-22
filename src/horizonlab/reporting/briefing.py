"""The written briefing and the daily, monthly and yearly reports, generated locally from stored records.

No language model is involved. Every sentence names its evidence class and the records behind it. Where a record is missing the
text says so instead of explaining anything.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..config import INSTRUMENTS
from ..research.metrics import compute
from ..util import D, D0, digest, iso, parse_iso
from .agenda import alerts, upcoming
from .project import ASSUMPTIONS, project
from .read import CATEGORIES, MARKET_LABEL, MARKETS, Period, Reader, TradeView, periods
from .story import SHORT_LABEL, closed_story, headline, mode_sentence, open_story, stop_risk
from .text import BASIS_HELP, ESTIMATE, HYPOTHETICAL, PENDING, RECORDED, Sentence, alloc, amount, count, join, pct, usd, when

SKIP_TEXT = {
    "INSUFFICIENT_DATA": "there was not enough price history", "REGIME_ABSTAIN": "the market fitted none of the tested situations", "SWITCH_COOLDOWN": "the bot had just changed strategy and was waiting",
    "NO_TREND": "there was no clear trend", "PRICE_AGAINST_TREND": "the price was on the wrong side of the trend", "TREND_DOWN_LONG_ONLY": "the trend was down and this market can only be bought",
    "NOT_STRETCHED": "the price was not stretched far enough", "NO_BREAKOUT": "the price had not broken out of its range", "STRATEGY_NOT_CONFIGURED": "no strategy is set up for that category",
    "STALE_QUOTE": "the price was too old", "STALE_FX_RATE": "the currency rate was too old", "SPREAD_TOO_WIDE": "the gap between buying and selling price was too wide",
    "NO_FORECAST": "there was no usable forecast", "EDGE_BELOW_COST": "the expected gain did not cover costs and uncertainty", "BELOW_VENUE_MINIMUM": "the affordable amount was below the venue's minimum",
    "CAPITAL_OCCUPIED": "the money was already in use", "EXIT_NOT_FEASIBLE": "the position could have become too small to sell", "ALREADY_HOLDING": "a trade of that kind was already open",
    "CONFLICTING_DIRECTION": "another plan held the opposite direction", "DAILY_LOSS_HALT": "new trades were paused after a daily loss", "DRAWDOWN_HALT": "new trades were stopped after a large drawdown",
    "RECONCILIATION_REVIEW": "unexplained account activity was under review", "PLAN_REJECTED": "the holding plan did not fit its category", "MISSED_WINDOW": "the entry window had passed",
    "PAUSED_BY_OWNER": "you had paused new trades", "DECLINED_BY_OWNER": "you declined the trade", "NOT_APPROVED_IN_TIME": "you did not approve the trade in time",
    "RISK_LEVEL_STOP": "the loss stop of the trading style you chose allowed no new trade"}


@dataclass
class Section:
    key: str
    title: str
    lines: list[Sentence] = field(default_factory=list)
    table: tuple[list[str], list[list[str]]] | None = None
    note: str = ""


# --- comparisons ---------------------------------------------------------------------------------------------------------
def _norm(cfg: dict[str, Any]) -> tuple[str, str, str, str]:
    """(benchmark, extension policy, key without those two, key that also ignores bot settings)."""
    x = {k: v for k, v in cfg.items() if k not in ("label", "is_comparison", "benchmark", "extension")}
    ext = {k: v for k, v in cfg["extension"].items() if k != "policy"}
    money = {k: cfg[k] for k in ("mode", "profile", "symbols", "multiplier", "costs", "synthetic", "seed") if k in cfg}
    return cfg["benchmark"], cfg["extension"]["policy"], digest(x | {"extension": ext}), digest(money)


def comparisons(r: Reader) -> list[dict[str, Any]]:
    """Stored runs with the same money, markets, costs and start, valued at the same moment. They are separate ledgers and never added together."""
    b0, p0, k0, m0 = _norm(r.run["config"])
    out = []
    for x in r.q("SELECT run_id, label, config, started_at FROM runs WHERE run_id<>? AND started_at=? AND mode=?", r.run_id, r.run["started_at"], r.run["mode"]):
        b, p, k, m = _norm(json.loads(x["config"]))
        if b != "none" and m == m0 and b != b0:
            kind = b
        elif b == "none" == b0 and k == k0 and p != p0:
            kind = f"policy:{p}"
        else:
            continue
        s = r.q("SELECT snapshot_id, equity_usd, nlv_usd, flows_usd, known_at FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' ORDER BY snapshot_id DESC LIMIT 1", x["run_id"])
        if not s:
            continue
        e, n, f = (D(s[0][c]) for c in ("equity_usd", "nlv_usd", "flows_usd"))
        out.append({"kind": kind, "run_id": x["run_id"], "label": x["label"], "equity": e, "nlv": n, "net": e - r.initial - f, "net_nlv": n - r.initial - f, "at": s[0]["known_at"], "snapshot": s[0]["snapshot_id"],
                    "comparable": r.now is not None and s[0]["known_at"] == r.now["known_at"]})
    order = {"cash": 0, "passive": 1, "policy:fixed": 2, "policy:dynamic": 3, "policy:always": 4, "policy:dynamic_any_pnl": 5}
    return sorted(out, key=lambda c: order.get(c["kind"], 9))


COMPARE_NAME = {"cash": "keeping everything in cash", "passive": "buying once and holding", "policy:fixed": "the same bot that always sells on schedule", "policy:dynamic": "the same bot with automatic extensions",
                "policy:always": "the same bot extending every eligible loser", "policy:dynamic_any_pnl": "the same bot testing winners and losers alike", "none": "the bot"}


# --- sections --------------------------------------------------------------------------------------------------------------
def money_section(r: Reader, p: Period) -> Section:
    s = Section("money", "What happened to my money?")
    ref = (("snapshot", str(r.now["snapshot_id"])),) if r.now else (("run", r.run_id),)
    n, each = len(r.sleeves), r.sleeves[0]["initial_usd"] if r.sleeves else "0"
    shape = {"per_instrument_10": f"{alloc(each)} for each of {count(n, 'instrument')}", "three_markets_30": f"{alloc(each)} for each of {count(n, 'market')}"}.get(r.run["profile"], f"{n} x {alloc(each)}")
    if n == 1:
        shape = f"one allocation of {alloc(each)}"
    s.lines.append(Sentence(f"{mode_sentence(r)} You started with {alloc(r.initial)}: {shape}.", RECORDED, (("run", r.run_id),), {"initial": r.initial}, "START"))
    if r.now is None:
        s.lines.append(Sentence("No valuation has been recorded yet, so there is no result to report.", RECORDED, (("run", r.run_id),), code="EMPTY"))
        return s
    e, cash, total = r.equity, D(r.now["cash_usd"]), r.money_change(Period("all", "", r.run["started_at"], r.at))
    s.lines.append(Sentence(f"On {when(r.now['known_at'])} the total is {usd(e)}, which is {usd(total['net'], True)} ({pct(total['net'] / r.initial * 100, signed=True)}) since the start.", RECORDED, ref,
                            {"equity": e, "net": total["net"]}, "TOTAL"))
    held = [t for t in r.real_trades if t.held]
    unsettled, residual = D(r.now["unsettled_usd"]), sum((t.value for t in r.real_trades if t.status == "CLOSED"), D0)
    inv = e - cash - residual
    parts = [f"{usd(cash)} is in cash"] + ([f"{usd(inv)} is in {count(len(held), 'open position')}"] if held else []) + \
        ([f"{usd(residual)} is in remainders of closed trades that are too small to sell"] if residual else [])
    if len(parts) == 1:
        s.lines.append(Sentence("All of it is in cash.", RECORDED, ref, {"cash": cash}, "ALL_CASH"))
    else:
        s.lines.append(Sentence(f"{join(parts)}.", RECORDED, ref, {"cash": cash, "invested": inv, "residual": residual}, "SPLIT"))
    if held:
        nlv = D(r.now["nlv_usd"])
        s.lines.append(Sentence(f"Selling everything at that moment was estimated to leave {usd(nlv)} after selling costs{', without those remainders' if residual else ''}.", ESTIMATE, ref, {"nlv": nlv}, "NLV"))
    if held:
        done = r.realized(Period("all", "", r.run["started_at"], r.at))
        s.lines.append(Sentence(f"Of the result since the start, {usd(done, True)} is realized and {usd(total['net'] - done, True)} depends on what is still open.", RECORDED, ref, {"realized": done, "open": total["net"] - done}, "REALIZED"))
    if unsettled:
        s.lines.append(Sentence(f"{usd(unsettled)} of the cash comes from recent sales and is not settled yet, so it cannot be used for a new purchase.", RECORDED, ref, {"unsettled": unsettled}, "UNSETTLED"))
    if p.key != "all":
        c = r.money_change(p)
        s.lines.append(Sentence(f"{p.label}: {result_words(c['net'])}, from {usd(c['start'])} to {usd(c['end'])}.", RECORDED, ref, {"period_net": c["net"], "period_start": c["start"]}, "PERIOD"))
    return s


def result_words(x: Decimal) -> str:
    return "no change" if x == 0 else f"{usd(x, True)}"


def in_period(ts: str | None, p: Period) -> bool:
    return bool(ts) and p.start < ts <= p.end


def activity_section(r: Reader, p: Period, limit: int = 8) -> Section:
    s = Section("activity", {"today": "What did the bot do in this session?", "mtd": "What did the bot do this month?", "ytd": "What did the bot do this year?"}.get(p.key, "What did the bot do?"))
    ts = [t for t in r.real_trades if t.category != "BENCH"]
    opened, closed = [t for t in ts if in_period(t.opened_at, p)], [t for t in ts if t.status == "CLOSED" and in_period(t.closed_at, p)]
    bench = [t for t in r.real_trades if t.category == "BENCH"]
    if r.run["config"]["benchmark"] == "cash":
        s.lines.append(Sentence("This comparison keeps all money in cash and never trades.", RECORDED, (("run", r.run_id),)))
        return s
    if bench:
        s.lines.append(Sentence(f"This comparison bought {join([t.symbol for t in bench])} once and holds.", RECORDED, tuple(("trade", t.id) for t in bench)))
        return s
    if not opened and not closed:
        s.lines.append(Sentence("No trade was opened or closed in this period.", RECORDED, (("run", r.run_id),), {"opened": 0, "closed": 0}, "NO_TRADES"))
    else:
        parts = []
        if opened:
            parts.append(f"opened {count(len(opened), 'trade')}")
        if closed:
            parts.append(f"closed {count(len(closed), 'trade')}, together {usd(sum((t.net for t in closed), D0), True)} over their whole life")
        s.lines.append(Sentence(f"The bot {' and '.join(parts)}.", RECORDED, tuple(("trade", t.id) for t in [*opened, *closed][:20]),
                                {"opened": len(opened), "closed": len(closed), "closed_net": sum((t.net for t in closed), D0)}, "TRADES"))
    if p.key == "today" or len(closed) <= 3:
        for t in closed[:limit]:
            st = [x for x in closed_story(r, t) if x.code not in ("MODE", "DONE")]
            for i, x in enumerate(st):
                s.lines.append(x if i else Sentence(f"{t.symbol}, {x.text[:1].lower()}{x.text[1:]}", x.basis, x.refs, x.facts, x.code))
    partial = [t for t in ts if in_period(t.opened_at, p) and any(o["trade_id"] == t.id and o["purpose"] == "entry" and D(o["doc"]["filled_qty"]) < D(o["doc"]["qty"]) for o in r.orders)]
    for t in partial[:limit]:
        o = next(o for o in r.orders if o["trade_id"] == t.id and o["purpose"] == "entry")
        rest = "the rest is still waiting" if o["state"] in ("NEW", "SUBMITTED", "ACKNOWLEDGED", "PARTIALLY_FILLED", "PENDING_CANCEL") else "the rest was canceled and its money released"
        s.lines.append(Sentence(f"Only part of the {headline(t)} entry filled: {o['doc']['filled_qty']} of {o['doc']['qty']}; {rest}.", RECORDED, (("order", o["order_id"]),), code="PARTIAL"))
    never = [t for t in r.trades.values() if t.status == "CANCELED" and in_period(t.created_at, p)]
    if never:
        s.lines.append(Sentence(f"{count(len(never), 'entry order')} never filled and used no money.", RECORDED, tuple(("trade", t.id) for t in never[:20]), {"never": len(never)}, "NEVER_FILLED"))
    rv = [x for x in r.reviews if in_period(x["known_at"], p)]
    if rv:
        ap = [x for x in rv if x["outcome"] == "approved"]
        el = [x for x in rv if x["eligible"]]
        s.lines.append(Sentence(f"{count(len(rv), 'exit review')} took place. {len(el)} concerned a losing trade that had moved the right way, and {len(ap)} {'was' if len(ap) == 1 else 'were'} extended.", RECORDED,
                                tuple(("extension review", x["review_id"]) for x in [*ap, *el][:20]) or (("run", r.run_id),), {"reviews": len(rv), "eligible": len(el), "approved": len(ap)}, "REVIEWS"))
    s.lines += skip_lines(r, p)
    return s


def skip_lines(r: Reader, p: Period) -> list[Sentence]:
    rows = r.q("SELECT reason_code, COUNT(*) n, MAX(decision_id) d FROM decisions WHERE run_id=? AND action='SKIP' AND known_at>? AND known_at<=? GROUP BY reason_code ORDER BY n DESC", r.run_id, p.start, p.end)
    if not rows:
        return []
    n = sum(x["n"] for x in rows)
    top = rows[0]
    out = [Sentence(f"It passed on {count(n, 'opportunity', 'opportunities')}. The most common reason, {count(top['n'], 'time')}: {SKIP_TEXT.get(top['reason_code'], top['reason_code'])}.", RECORDED,
                    (("decision", top["d"]),), {"skipped": n, "top": top["n"]}, "SKIPS")]
    occ = next((x for x in rows if x["reason_code"] == "CAPITAL_OCCUPIED"), None)
    if occ and occ is not top:
        out.append(Sentence(f"{count(occ['n'], 'opportunity was', 'opportunities were')} skipped because the money was already in use.", RECORDED, (("decision", occ["d"]),), {"occupied": occ["n"]}, "OCCUPIED"))
    return out


def open_section(r: Reader) -> Section:
    s = Section("open", "What do I hold now?")
    held = [t for t in r.real_trades if t.held]
    if not held:
        s.lines.append(Sentence("Nothing. There is no open position.", RECORDED, (("run", r.run_id),), code="NONE_OPEN"))
    for t in held:
        s.lines += open_story(r, t)
    risk = [(t, x) for t in held if (x := stop_risk(t)) is not None]
    if risk:
        x = sum((v for _, v in risk), D0)
        s.lines.append(Sentence(f"If {'its protective stop' if len(risk) == 1 else 'all protective stops'} were hit from here, about {usd(x)} more would be lost. A price gap can make it more.", ESTIMATE,
                                tuple(("trade", t.id) for t, _ in risk), {"risk": x}, "OPEN_RISK"))
    return s


def compare_section(r: Reader) -> Section:
    s = Section("compare", "Would something simpler have done better?")
    if r.now is None:
        return s
    me = r.equity
    names = {"cash": "Keeping everything in cash", "passive": "Buying once and holding", "policy:fixed": "Always selling on the original date", "policy:always": "Extending every eligible loser",
             "policy:dynamic": "Allowing automatic extensions", "policy:dynamic_any_pnl": "Testing extensions for winners and losers alike"}
    for c in comparisons(r):
        if not c["comparable"]:
            continue
        d = c["equity"] - me
        tail = "the same as this run" if d == 0 else f"{usd(abs(d))} {'more' if d > 0 else 'less'} than this run"
        s.lines.append(Sentence(f"{names[c['kind']]} would have left {usd(c['equity'])}, {tail}.", HYPOTHETICAL, (("run", c["run_id"]), ("snapshot", str(c["snapshot"]))), {"equity": c["equity"], "difference": d},
                                f"VS_{c['kind']}"))
    if not s.lines:
        s.lines.append(Sentence("No comparison run with the same money, markets and dates is stored in this database.", RECORDED, (("run", r.run_id),), code="NO_COMPARISON"))
    x = extension_totals(r)
    if x["approved"]:
        s.lines.append(Sentence(f"The {count(x['approved_scored'], 'extension')} that finished {'has' if x['approved_scored'] == 1 else 'have'} so far {'earned' if x['approved_diff'] > 0 else 'cost'} {amount(x['approved_diff'])} "
                                "in total compared with selling on the original dates.", HYPOTHETICAL, tuple(("extension outcome", i) for i in x["approved_ids"][:20]), {"extension_total": x["approved_diff"]}, "EXTENSIONS_TOTAL")
                       if x["approved_scored"] else Sentence("Extensions were made, but none has finished yet.", PENDING, tuple(("extension review", i) for i in x["approved_ids"]), code="EXTENSIONS_PENDING"))
    return s


def extension_totals(r: Reader) -> dict[str, Any]:
    ap = [x for x in r.reviews if x["outcome"] == "approved"]
    sc = [x for x in ap if x["scored"]]
    den = [x for x in r.reviews if x["outcome"] == "denied" and x["scored"]]
    return {"approved": len(ap), "approved_scored": len(sc), "approved_diff": sum((D(x["scored"]["extension_minus_exit_usd"]) for x in sc), D0), "approved_ids": [x["review_id"] for x in sc or ap],
            "denied_scored": len(den), "denied_diff": sum((D(x["scored"]["extension_minus_exit_usd"]) for x in den), D0), "eligible": sum(1 for x in r.reviews if x["eligible"]), "reviews": len(r.reviews)}


def cost_section(r: Reader, p: Period) -> Section:
    s = Section("costs", "What did trading cost?")
    c = costs(r)
    ref = (("run", r.run_id),)
    if not r.real_trades:
        s.lines.append(Sentence("Nothing. No trade has been made.", RECORDED, ref, {"total": D0}, "NO_COST"))
        return s
    gross = sum((t.price_result or D0 for t in r.real_trades), D0)
    s.lines.append(Sentence(f"Since the start, price moves alone {'earned' if gross >= 0 else 'lost'} {usd(abs(gross))}. Trading costs took {usd(c['total'])}.", RECORDED, ref, {"gross": gross, "total": c["total"]}, "COSTS"))
    s.lines.append(Sentence(f"Of that, {usd(c['fees'])} were fees, {usd(c['spread'])} the gap between buying and selling prices and {usd(c['slippage'])} price slippage. The gap and slippage are already inside the prices paid.",
                            RECORDED, ref, {"fees": c["fees"], "spread": c["spread"], "slippage": c["slippage"]}, "COST_PARTS"))
    if c["financing"]:
        s.lines.append(Sentence(f"Holding currency positions overnight {'cost' if c['financing'] < 0 else 'earned'} {usd(abs(c['financing']))}.", RECORDED, ref, {"financing": c["financing"]}, "FINANCING"))
    if c["dividends"]:
        s.lines.append(Sentence(f"Dividends added {usd(c['dividends'])}.", RECORDED, ref, {"dividends": c["dividends"]}, "DIVIDENDS"))
    s.lines += currency_lines(r) + cash_lines(r)
    return s


def currency_lines(r: Reader) -> list[Sentence]:
    """Where exchange rates mattered: currency trades, and the rate used for the dollar token that crypto is bought with."""
    ref, out = (("run", r.run_id),), []
    fx = [t for t in r.real_trades if t.market == "fx"]
    if fx:
        v = sum((t.price_result or D0 for t in fx), D0)
        out.append(Sentence(f"Exchange rate moves in {count(len(fx), 'currency trade')} {'earned' if v >= 0 else 'lost'} {usd(abs(v))} before costs. This is part of the price moves above.", RECORDED, ref, {"fx": v}, "CURRENCY"))
    rates = {D(x[0]) for x in r.q("SELECT DISTINCT usd_rate FROM cash_entries WHERE run_id=? AND asset='USDT'", r.run_id)}
    if rates == {Decimal(1)}:
        out.append(Sentence("USDT was valued at exactly $1.00 throughout, so it added no currency gain or loss. That is an assumption.", RECORDED, ref, code="USDT_PAR"))
    elif rates:
        v = r.grid(Period("all", "", r.run["started_at"], r.at))["unassigned_net"]
        out.append(Sentence(f"Changes in the value of USDT and the cost of converting it came to {usd(v, True)}.", RECORDED, ref, {"usdt": v}, "USDT_RATE"))
    return out


def cash_lines(r: Reader) -> list[Sentence]:
    """How much of the money was waiting. No interest on cash is modelled, so waiting money earned nothing."""
    share = compute(r.c, r.run_id).get("average_exposure_pct")
    if share is None:
        return []
    out = [Sentence(f"On average {pct(share, 0)} of the money was invested. The rest waited in cash, where it earned nothing because no interest is assumed.", RECORDED, (("run", r.run_id),), {"invested": share}, "CASH_SHARE")]
    other = next((c for c in comparisons(r) if c["kind"] == "passive"), None)
    theirs = compute(r.c, other["run_id"]).get("average_exposure_pct") if other else None
    if theirs is not None:
        out.append(Sentence(f"Buying once and holding had {pct(theirs, 0)} invested on average.", HYPOTHETICAL, (("run", other["run_id"]),), {"invested": theirs}, "CASH_SHARE_PASSIVE"))
    return out


def costs(r: Reader, trades: list[TradeView] | None = None) -> dict[str, Decimal]:
    ts = r.real_trades if trades is None else trades
    c = {k: sum((t.costs[k] for t in ts), D0) for k in ("fees", "spread", "slippage", "financing", "dividends")}
    return c | {"total": c["fees"] + c["spread"] + c["slippage"] - sum((min(D0, t.costs["financing"]) for t in ts), D0)}


def forecast_section(r: Reader, p: Period) -> Section:
    s = Section("forecasts", "Were the forecasts right?")
    nm = {"SESSION_1": "Next session", "MONTH_1": "One month", "YEAR_1": "One year"}
    if not r.q("SELECT 1 FROM forecasts WHERE book_id=? AND horizon IN ('SESSION_1','MONTH_1','YEAR_1') LIMIT 1", r.run["book_id"]):
        nm = {"DIAG_5BAR": "Five bar"}           # a run that only uses the diagnostic horizon reports that one
    marks = ",".join("?" * len(nm))
    rows = r.q("SELECT f.horizon, COUNT(*) n, SUM(s.direction_correct=1) ok, SUM(s.direction_correct IS NOT NULL) d, AVG(CAST(s.abs_error AS REAL)) mae, "
               "(SELECT AVG(CAST(z.abs_error AS REAL)) FROM forecast_scores z JOIN forecasts g USING(forecast_id) WHERE g.book_id=f.book_id AND g.model='zero' AND g.horizon=f.horizon AND z.status='SCORED' AND z.known_at>? "
               "AND z.known_at<=?) zero FROM forecasts f JOIN forecast_scores s USING(forecast_id) WHERE f.book_id=? AND f.model='ridge' AND s.status='SCORED' AND s.known_at>? AND s.known_at<=? "
               f"AND f.horizon IN ({marks}) GROUP BY f.horizon", p.start, p.end, r.run["book_id"], p.start, p.end, *nm)
    by = {x["horizon"]: x for x in rows}
    for h in nm:
        x = by.get(h)
        if x is None:
            n = r.q("SELECT COUNT(*) FROM forecasts WHERE book_id=? AND horizon=? AND model='ridge' AND status='ISSUED'", r.run["book_id"], h)[0][0]
            if n:
                s.lines.append(Sentence(f"{nm[h]} forecasts: none reached its date in this period.", PENDING, (("forecast book", r.run["book_id"]),), code=f"{h}_PENDING"))
            continue
        better = x["zero"] is not None and x["mae"] < x["zero"]
        s.lines.append(Sentence(f"{nm[h]} forecasts: {x['n']} reached {'its' if x['n'] == 1 else 'their'} date; the direction was right {pct(100 * x['ok'] / x['d'], 0) if x['d'] else 'n/a'} of the time. The average miss was {pct(100 * x['mae'])}, "
                                f"{'smaller' if better else 'not smaller'} than the {pct(100 * x['zero'])} from simply assuming no change.", RECORDED, (("forecast book", r.run["book_id"]),),
                                {"n": x["n"], "mae": x["mae"], "zero": x["zero"]}, h))
    if not s.lines:
        s.lines.append(Sentence("No forecast is stored for this run.", RECORDED, (("run", r.run_id),), code="NO_FORECASTS"))
    return s


def status_section(r: Reader) -> Section:
    s = Section("status", "Is anything wrong?")
    al = alerts(r)
    for a in [x for x in al if x["state"] != "info"]:
        s.lines.append(Sentence(f"{a['what']} {a['action']} What clears it: {a['resume'][:1].lower()}{a['resume'][1:]}", RECORDED, (a["ref"],), code=a["kind"]))
    res = [x for x in al if x["kind"] == "RESIDUAL"]
    if res:
        s.lines.append(Sentence(f"{count(len(res), 'small remainder')} of closed trades cannot be sold because the venue has a minimum order size. They are counted in the total.", RECORDED, tuple(x["ref"] for x in res[:20]), code="RESIDUALS"))
    stale = [f for f in r.feeds if f["status"] in ("STALE", "NO DATA")]
    if stale and r.now is not None:
        s.lines.append(Sentence(f"The price of {join([f['symbol'] for f in stale])} was old or missing at this time, so its value may be out of date.", RECORDED, (("snapshot", str(r.now["snapshot_id"])),), code="STALE"))
    x = r.last_reconciliation
    if x and x["status"] == "OK":
        s.lines.append(Sentence(f"The ledger was last checked against {'the venue' if r.run['mode'] == 'paper' else 'the simulated broker'} on {when(x['known_at'])} and matched.", RECORDED, (("reconciliation", str(x["seq"])),), code="RECONCILED"))
    elif x is None:
        s.lines.append(Sentence("The ledger has not been checked against the broker yet.", PENDING, (("run", r.run_id),), code="NOT_RECONCILED"))
    if not [x for x in al if x["state"] != "info"] and not stale:
        s.lines.insert(0, Sentence("Nothing needs your attention.", RECORDED, (("run", r.run_id),), code="ALL_FINE"))
    return s


def next_section(r: Reader, limit: int = 6) -> Section:
    s = Section("next", "What happens next?")
    seen: list[dict[str, Any]] = [x for x in upcoming(r) if x["kind"] in ("scan", "exit review", "hard limit")]
    for x in seen[:limit]:
        ref = (("trade", x["trade_id"]),) if x["trade_id"] else (("run", r.run_id),)
        s.lines.append(Sentence(f"{when(x['at'], venue=x['tz'])}: {x['what']}.", PENDING, ref, code=x["kind"]))
    if not s.lines:
        s.lines.append(Sentence("Nothing is scheduled for this run.", RECORDED, (("run", r.run_id),)))
    return s


def project_section(r: Reader) -> Section:
    s = Section("projection", "Where could my portfolio be next?")
    if r.now is None:
        return s
    px = project(r)
    for x in px:
        if not x["positions"]:
            s.lines.append(Sentence(f"{x['label']}: {usd(x['base'])}, unchanged, because everything is in cash and no new trade is assumed.", ESTIMATE, (("snapshot", str(r.now["snapshot_id"])),), {"base": x["base"]}, x["key"]))
        else:
            fid = tuple(("forecast", y["forecast_id"]) for y in x["rows"] if y["owned"] and y["forecast_id"])
            s.lines.append(Sentence(f"{x['label']} ({when(x['end'])}): {usd(x['base'])} if the forecasts happen exactly, {usd(x['down'])} if every position does badly together, {usd(x['up'])} if every position does well together.",
                                    ESTIMATE, tuple(dict.fromkeys(fid)) or (("snapshot", str(r.now["snapshot_id"])),), {k: x[k] for k in ("base", "down", "up")}, x["key"]))
    s.note = " ".join(ASSUMPTIONS)
    return s


def books_section(r: Reader, p: Period) -> Section:
    g = r.grid(p)
    head = ["Market", *(SHORT_LABEL[c] for c in g["categories"]), "Total"]
    rows = []
    for m in MARKETS:
        cells = [g["cells"][(m, c)] for c in g["categories"]]
        if not any(INSTRUMENTS[x].market == m for x in r.run["config"]["symbols"]):
            continue
        rows.append([MARKET_LABEL[m], *(usd(x["net"], True) for x in cells), usd(sum((x["net"] for x in cells), D0), True)])
    rows.append(["Total", *(usd(sum((g["cells"][(m, c)]["net"] for m in MARKETS), D0), True) for c in g["categories"]), usd(g["trade_net"], True)])
    if g["unassigned_net"]:
        rows.append(["Cash movements outside trades", *([""] * len(g["categories"])), usd(g["unassigned_net"], True)])
    return Section("books", f"Result by market and holding plan. {p.label}", [], (head, rows), f"The total equals the change of the whole portfolio in the period ({usd(g['change'], True)}).")


def closed_section(r: Reader, p: Period) -> Section:
    ts = [t for t in r.real_trades if t.status == "CLOSED" and in_period(t.closed_at, p)]
    rows = [[t.short_id, t.symbol, SHORT_LABEL[t.category], t.strategy, t.opened_at[:10], t.closed_at[:10], usd(t.price_result, True), usd(t.total_cost), usd(t.net, True), t.exit_reason] for t in ts]
    s = Section("closed", "Trades closed in this period", [], (["Trade", "Instrument", "Plan", "Strategy", "Opened", "Closed", "Price result", "Costs", "Net", "Exit"], rows) if rows else None)
    if not rows:
        s.lines.append(Sentence("None.", RECORDED, (("run", r.run_id),)))
    return s


def metric_text(v: Any, unit: str = "") -> str:
    if isinstance(v, dict):
        return f"n/a ({v['na']})"
    return "n/a" if v is None else pct(v) if unit == "%" else usd(v, True) if unit == "$" else f"{float(v):.2f}"


def metrics_section(r: Reader) -> Section:
    m = compute(r.c, r.run_id)
    if "net_usd" not in m:
        return Section("metrics", "Numbers since the start", [Sentence("No valuation has been recorded yet.", RECORDED, (("run", r.run_id),))])
    rows = [["Net result", metric_text(m["net_usd"], "$")], ["Net result after estimated selling costs", metric_text(m["net_nlv_usd"], "$")], ["Return on starting money", metric_text(m["net_pct"], "%")],
            ["Largest fall from a high", metric_text(m["max_drawdown_pct"], "%")], ["Closed trades", str(m["closed_trades"])], ["Closed trades that made money", metric_text(m["win_rate_pct"], "%")],
            ["Open trades", str(m["open_trades"])], ["Open trades losing after selling costs", str(m["open_losers"])], ["Average result per closed trade", metric_text(m["expectancy_usd"], "$")],
            ["Profit factor", metric_text(m["profit_factor"])], ["Sharpe (365 days)", metric_text(m["sharpe"])], ["Sortino (365 days)", metric_text(m["sortino"])], ["Calmar", metric_text(m["calmar"])],
            ["Average share of money invested", metric_text(m["average_exposure_pct"], "%")], ["Times the money was turned over", metric_text(m["turnover_x"])]]
    return Section("metrics", "Numbers since the start", [], (["Measure", "Value"], rows), "Formulas and reasons for n/a are in docs/METRICS.md.")


# --- assembled reports -------------------------------------------------------------------------------------------------------
KINDS = {"daily": "today", "monthly": "mtd", "yearly": "ytd"}


def brief(r: Reader, key: str = "today") -> list[Section]:
    p = periods(r.run["started_at"], r.at)[key]
    return [money_section(r, p), activity_section(r, p), open_section(r), forecast_section(r, p), compare_section(r), status_section(r), next_section(r)]


def report(r: Reader, kind: str) -> tuple[str, list[Section]]:
    p = periods(r.run["started_at"], r.at)[KINDS[kind]]
    secs = [money_section(r, p), activity_section(r, p)]
    if kind != "daily":
        secs += [books_section(r, p), closed_section(r, p)]
    secs += [open_section(r), compare_section(r), cost_section(r, p), forecast_section(r, p), project_section(r), status_section(r), next_section(r)]
    if kind == "yearly":
        secs.append(metrics_section(r))
    return f"{kind.capitalize()} report. {p.label}", secs


def markdown(r: Reader, title: str, secs: list[Section], reword: dict[str, str] | None = None) -> str:
    """Markdown with a numbered record list, so every sentence can be traced."""
    refs: dict[tuple[str, str], int] = {}
    out = [f"# {title}", "", f"{r.run['label']}", "", f"- Mode: **{r.mode_label}**", f"- Money: {r.profile_label}", f"- As of: {when(r.at)} ({r.at})", f"- Run: `{r.run_id}`", ""]
    if r.run["synthetic"]:
        out += ["> Prices in this run are invented by a seeded generator or a fixture. The result says nothing about real trading performance.", ""]
    for s in secs:
        if not s.lines and not s.table:
            continue
        out += [f"## {s.title}", ""]
        for x in s.lines:
            tag = "" if x.basis == RECORDED else f" *[{x.basis.lower()}]*"
            marks = "".join(f"[{refs.setdefault(k, len(refs) + 1)}]" for k in x.refs[:6])
            out.append(f"- {x.text}{tag} {marks}".rstrip())
            if reword and x.text in reword:
                out.append(f"  - Reworded by a language model from the sentence above: {reword[x.text]}")
        if s.table:
            h, rows = s.table
            out += ["", "| " + " | ".join(h) + " |", "|" + "---|" * len(h), *("| " + " | ".join(str(c) for c in row) + " |" for row in rows)]
        if s.note:
            out += ["", s.note]
        out.append("")
    out += ["## How to read this", "", "Sentences without a mark are recorded facts.", *(f"- *[{k.lower()}]* {v}" for k, v in BASIS_HELP.items() if k != RECORDED), "", "## Records", "",
            *(f"{n}. {k[0]} `{k[1]}`" for k, n in refs.items()), ""]
    return "\n".join(out)


def snapshot_for(path: Path | str, run_id: str, kind: str, on: str) -> str:
    """The moment a report for a given day, month or year describes: its last valuation."""
    d = datetime.strptime(on + ("-01-01" if len(on) == 4 else "-01" if len(on) == 7 else ""), "%Y-%m-%d")
    if kind == "daily":
        end = d + timedelta(days=1)
    elif kind == "monthly":
        end = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    else:
        end = d.replace(year=d.year + 1, month=1, day=1)
    lim = end.strftime("%Y-%m-%dT%H:%M:%SZ")
    with Reader(path, run_id, lim) as r:
        if r.now is None:
            raise SystemExit(f"{run_id} has no valuation on or before {lim}")
        return r.now["known_at"]


_ = (Counter, iso, parse_iso, CATEGORIES)

"""Sentences about one trade. They only restate stored records: nothing here guesses why a price moved."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from ..calendars import get_calendar
from ..config import INSTRUMENTS
from ..horizons import extension_window, plan_dates
from ..util import D, D0, parse_iso
from .read import Reader, TradeView
from .text import ESTIMATE, HYPOTHETICAL, PENDING, RECORDED, Sentence, alloc, amount, day, price, result, usd, when

SHORT_LABEL = {"SHORT": "Short term", "MID": "Mid term", "LONG": "Long term", "BENCH": "Benchmark"}
EXIT_TEXT = {
    "PLANNED_DEADLINE": "it reached its planned exit date", "REVISED_DEADLINE": "it reached the extended exit date", "PROTECTIVE_STOP": "the price reached the protective stop",
    "TARGET_REACHED": "it reached its profit target", "THESIS_BROKEN": "the reason for the trade no longer held", "MANDATORY_FLAT": "this preset must be out of the market before the session ends",
    "DELISTED": "the instrument was delisted", "MANUAL": "it was closed by hand"}
HORIZON_PHRASE = {"DIAG_5BAR": "over the next five 30 minute bars", "SESSION_1": "for the next session", "MONTH_1": "for the next month", "YEAR_1": "for the next year",
                  "CONT_SESSION_1": "for one more session", "CONT_DAY_7": "for seven more days", "CONT_MONTH_1": "for one more month"}


def venue_tz(symbol: str) -> str:
    return str(get_calendar(INSTRUMENTS[symbol].calendar).tz)


def side_word(t: TradeView) -> str:
    return "Bought" if t.direction > 0 else "Sold short"


def direction_word(x: int) -> str:
    return "rise" if x > 0 else "fall"


def moved_word(x: int) -> str:
    return "risen" if x > 0 else "fallen"


def in_mode(r: Reader) -> str:
    return "In this replay" if r.replay else "In this paper run" if r.run["mode"] == "paper" else "In this run"


def mode_sentence(r: Reader) -> str:
    return {"offline": "Synthetic replay.", "replay": "Historical replay with simulated orders.", "paper": "Paper trading, no real money.", "shadow": "Shadow run, no orders were sent.",
            "live": "Live trading."}[r.run["mode"]]


def only_trade(r: Reader, t: TradeView) -> bool:
    """True when nothing else has touched this allocation, so its balance and the trade result are the same story."""
    return all(x.id == t.id or x.sleeve_id != t.sleeve_id for x in r.real_trades)


def sleeve_initial(r: Reader, t: TradeView) -> Decimal:
    return next(D(s["initial_usd"]) for s in r.sleeves if s["sleeve_id"] == t.sleeve_id)


def reviews_of(r: Reader, t: TradeView) -> list[dict[str, Any]]:
    return [x for x in r.reviews if x["trade_id"] == t.id]


def exit_reason_text(code: str | None) -> str:
    return EXIT_TEXT.get(code or "", f"of the recorded reason {code}")


def closed_story(r: Reader, t: TradeView) -> list[Sentence]:
    ref, net = (("trade", t.id),), t.net or D0
    out = [Sentence(f"{SHORT_LABEL[t.category]} trade closed.", RECORDED, ref, code="CLOSED"), Sentence(mode_sentence(r), RECORDED, (("run", r.run_id),), code="MODE")]
    ext = next((x for x in reviews_of(r, t) if x["outcome"] == "approved"), None)
    alone, cap = only_trade(r, t), sleeve_initial(r, t)
    if ext:
        d, rr = ext["detail"], (("extension review", ext["review_id"]),)
        life = D(d["exit_now"]["lifetime_usd"])
        out.append(Sentence(f"At the original deadline, the price had {moved_word(t.direction)} as predicted.", RECORDED, rr, {"move": D(d["observed_move"])}, "DIRECTION_AT_DEADLINE"))
        out.append(Sentence(f"Selling then was estimated to leave {usd(cap + life)} of your {alloc(cap)} after fees." if alone else
                            f"Selling then was estimated to leave this trade {usd(-life)} short after fees.", ESTIMATE, rr, {"exit_now_net": life, "balance": cap + life}, "EXIT_THEN"))
        if ext["reason_code"] == "ALWAYS_EXTEND_RESEARCH":
            out.append(Sentence("This research run extends every eligible losing trade once, without testing whether waiting is worth it.", RECORDED, rr, code="EXTENDED_BY_RULE"))
        else:
            c = D(d["conservative_usd"])
            out.append(Sentence(f"The bot extended once because its estimate, after an uncertainty deduction, favored holding by {amount(c)}.", ESTIMATE, rr, {"conservative": c}, "EXTENDED"))
        out.append(Sentence(f"The later sale left {usd(cap + net)}." if alone else f"The later sale {result(net)} over the whole trade.", RECORDED, ref, {"net": net, "balance": cap + net}, "RESULT"))
        o = ext["scored"]
        if o:
            diff = D(o["extension_minus_exit_usd"])
            tail = f"waiting cost {amount(diff)} compared with the scheduled exit." if diff < 0 else \
                f"waiting earned {amount(diff)} more than the estimated scheduled exit." if diff > 0 else "waiting made no difference compared with the scheduled exit."
            out.append(Sentence(f"{in_mode(r)}, {tail}", HYPOTHETICAL, (("extension outcome", ext["review_id"]),), {"difference": diff}, "WAITING_RESULT"))
        else:
            out.append(Sentence("The comparison with the scheduled exit is not complete yet.", PENDING, rr, code="WAITING_PENDING"))
        if t.exit_reason not in ("REVISED_DEADLINE",):
            out.append(Sentence(f"It was sold because {exit_reason_text(t.exit_reason)}.", RECORDED, ref, code="EXIT_REASON"))
    else:
        early = bool(t.active_deadline) and t.closed_at < t.active_deadline
        out.append(Sentence(f"The bot {'sold' if t.direction > 0 else 'bought back'}{f' early, before the planned exit of {when(t.active_deadline)},' if early else ''} because {exit_reason_text(t.exit_reason)}.",
                            RECORDED, ref, code="EXIT_REASON"))
        if t.price_result is not None and t.price_result > 0 >= net:
            out.append(Sentence(f"The price moved the right way and was worth {usd(t.price_result)}, but costs of {usd(t.total_cost)} were larger.", RECORDED, ref,
                                {"price_result": t.price_result, "costs": t.total_cost}, "FEES_ERASED"))
        elif t.price_result is not None and t.total_cost > 0:
            p, c = t.price_result, t.total_cost
            income = net - p + c
            out.append(Sentence(("The price did not move" if p == 0 else f"The price move {'earned' if p > 0 else 'lost'} {usd(abs(p))}") + f" and costs took {'another ' if p < 0 else ''}{usd(c)}."
                                + (f" Dividends and interest added {usd(income)}." if income > 0 else ""), RECORDED, ref, {"price_result": p, "costs": c, "income": income}, "PRICE_AND_COSTS"))
        out.append(Sentence(f"{alloc(cap)} became {usd(cap + net)}." if alone else f"The trade {result(net)} after all costs.", RECORDED, ref, {"net": net, "balance": cap + net}, "RESULT"))
        den = next((x for x in reviews_of(r, t) if x["eligible"]), None)
        if den and den["outcome"] != "approved":
            out += denial_story(r, den)
        out += outcome_of_forecast(r, t)
    if t.qty != 0:
        out.append(Sentence(f"A remainder worth {usd(t.value)} is too small for the venue to sell and stays in the account.", RECORDED, ref, {"residual": t.value}, "RESIDUAL"))
    if t.overdue_since:
        out.append(Sentence(f"The exit was late: it was marked overdue on {when(t.overdue_since)}.", RECORDED, ref, code="LATE"))
    out.append(Sentence("This position is now closed.", RECORDED, ref, code="DONE"))
    return out


def miss_text(r: Reader, f: dict[str, Any]) -> tuple[str, dict[str, Any], tuple]:
    """How far a scored forecast missed, next to the no change forecast for the same instrument and dates."""
    miss, b = 100 * D(f["abs_error"]), r.baseline_of(f)
    if b is None or b["score_status"] != "SCORED":
        return f"missed by {miss:.2f} percentage points.", {"miss": miss}, ()
    zero = 100 * D(b["abs_error"])
    return f"missed by {miss:.2f} percentage points. Assuming no change would have missed by {zero:.2f}.", {"miss": miss, "zero_miss": zero}, (("forecast", b["forecast_id"]),)


def outcome_of_forecast(r: Reader, t: TradeView) -> list[Sentence]:
    """What became of the forecast behind a closed trade. It keeps its own date, whenever the trade ended."""
    f = r.forecast(t.forecast_id)
    if not f or f["status"] != "ISSUED" or f["predicted_return"] is None:
        return []
    ref, p = (("forecast", f["forecast_id"]),), D(f["predicted_return"]) * 100
    first = f"The forecast was a move of {p:+.2f}%."
    if f["score_status"] == "SCORED":
        a, (tail, facts, more) = D(f["actual_return"]) * 100, miss_text(r, f)
        way = {1: "the direction was right and it", 0: "the direction was wrong and it"}.get(f["direction_correct"], "it")
        return [Sentence(f"{first} By its date the price had moved {a:+.2f}%, so {way} {tail}", RECORDED, ref + more, {"predicted": p, "actual": a} | facts, "FORECAST_RESULT")]
    if f["score_status"] == "MISSING":
        return [Sentence(f"{first} No price was available on its date, so it could not be scored.", RECORDED, ref, {"predicted": p}, "FORECAST_MISSING")]
    return [Sentence(f"{first} It is due on {when(f['matures_at'])} and has no result yet.", PENDING, ref, {"predicted": p}, "FORECAST_PENDING")]


def denial_story(r: Reader, v: dict[str, Any]) -> list[Sentence]:
    d, rr = v["detail"], (("extension review", v["review_id"]),)
    out = [Sentence(f"Waiting longer was considered and refused: {lower_first(v['reason'])}", RECORDED, rr, code="EXTENSION_DENIED")]
    if d.get("incremental_usd") is not None and d.get("uncertainty_usd") is not None:
        inc, u, c = D(d["incremental_usd"]), D(d["uncertainty_usd"]), D(d["conservative_usd"])
        out.append(Sentence(f"The estimate for waiting was {usd(inc, True)}, the uncertainty deduction {usd(u)}, leaving {usd(c, True)} against a required {usd(d['hurdle_usd'])}.", ESTIMATE, rr,
                            {"incremental": inc, "uncertainty": u, "conservative": c, "hurdle": D(d["hurdle_usd"])}, "DENIAL_ARITHMETIC"))
    if v["scored"]:
        x = D(v["scored"]["extension_minus_exit_usd"])
        out.append(Sentence(f"Looking back, waiting would have ended {amount(x)} {'better' if x > 0 else 'worse'} than the exit." if x else "Looking back, waiting would have made no difference.",
                            HYPOTHETICAL, (("extension outcome", v["review_id"]),), {"difference": x}, "DENIAL_HINDSIGHT"))
    return out


def lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s[:3] not in ("ADX", "RSI", "EMA") else s


def headline(t: TradeView) -> str:
    return f"{t.symbol} {SHORT_LABEL[t.category].lower()} trade {t.short_id}"


def open_story(r: Reader, t: TradeView) -> list[Sentence]:
    ref, tz, out = (("trade", t.id),), venue_tz(t.symbol), []
    if t.net is not None:
        out.append(Sentence(f"{headline(t)} is open: {result(t.net)} so far at the last price; {usd(t.net_after_exit, True)} if sold now after estimated selling costs.", ESTIMATE, ref,
                            {"net": t.net, "net_after_exit": t.net_after_exit}, "OPEN_RESULT"))
    else:
        out.append(Sentence(f"{headline(t)} was opened after the last valuation, so it has no result yet.", PENDING, ref, code="NOT_VALUED"))
    if t.category == "BENCH":
        return out
    out.append(Sentence(f"Its {'extended' if t.extensions else 'planned'} exit review is {when(t.active_deadline, venue=tz)}.", RECORDED, ref, code="NEXT_DATE"))
    if t.overdue_since:
        out.append(Sentence(f"It is overdue: the exit was asked for on {when(t.exit_requested_at)} and could not be completed yet.", RECORDED, ref, code="OVERDUE"))
    return out


def why_holding(r: Reader, t: TradeView) -> list[Sentence]:
    """Answer to: why am I still holding this?"""
    if t.status == "PLANNED":
        return [Sentence("Nothing is held yet. The entry order is waiting to fill.", RECORDED, (("trade", t.id),))]
    if t.status == "CLOSED":
        return [Sentence(f"You are not. It was closed on {when(t.closed_at)} because {exit_reason_text(t.exit_reason)}.", RECORDED, (("trade", t.id),))]
    if t.status == "CANCELED":
        return [Sentence("You are not. The entry order never filled, so no money was used.", RECORDED, (("trade", t.id),))]
    if t.category == "BENCH":
        return [Sentence("This is the buy and hold comparison. It never sells.", RECORDED, (("trade", t.id),))]
    d = next(iter(r.decisions(t.id, limit=1)), None)
    out = []
    if t.exit_requested_at:
        out.append(Sentence(f"The bot is trying to leave because {exit_reason_text(t.exit_reason)}, but the order has not completed.", RECORDED, (("trade", t.id),)))
    elif d is not None:
        out.append(Sentence(f"Last check on {when(d['known_at'])}: {lower_first(d['reason'])}", RECORDED, (("decision", d["decision_id"]),)))
    out.append(Sentence(f"The reason recorded at entry: {lower_first(t.thesis)}", RECORDED, (("decision", t.decision_id),)))
    if t.extensions:
        v = next((x for x in reviews_of(r, t) if x["outcome"] == "approved"), None)
        if v:
            out.append(Sentence(f"The exit date was moved once, from {day(t.original_deadline)} to {day(t.active_deadline)}. It cannot be moved again.", RECORDED, (("extension review", v["review_id"]),)))
    return out


def what_exits(r: Reader, t: TradeView) -> list[Sentence]:
    """Answer to: what would make it exit?"""
    if t.status not in ("OPEN", "PLANNED") or t.category == "BENCH":
        return []
    ref, tz = (("trade", t.id),), venue_tz(t.symbol)
    w = "falls to" if t.direction > 0 else "rises to"
    out = [Sentence(f"The price {w} the protective stop at {price(t.stop_price)}.", RECORDED, ref, {"stop": D(t.stop_price)})]
    if t.take_profit:
        out.append(Sentence(f"The price reaches the profit target at {price(t.take_profit)}.", RECORDED, ref))
    out.append(Sentence(f"The reason breaks: {lower_first(t.invalidation)}", RECORDED, ref))
    if t.active_deadline:
        out.append(Sentence(f"The {'extended' if t.extensions else 'planned'} exit review on {when(t.active_deadline, venue=tz)}.", RECORDED, ref))
        if t.extensions:
            out.append(Sentence("No further extension is possible.", RECORDED, ref))
        elif t.mandatory_flat:
            out.append(Sentence("This preset can never be extended.", RECORDED, ref))
        else:
            nx = extension_to(r, t)
            if nx:
                out.append(Sentence(f"At that review it may wait once more, until {when(nx, venue=tz)} at the latest, but only if it is losing after costs, the price has moved the predicted way "
                                    "and the estimate clears the uncertainty deduction.", RECORDED, ref))
        out.append(Sentence(f"The hard limit is {when(t.hard_limit, venue=tz)}.", RECORDED, ref))
    else:
        out.append(Sentence("Exit dates are set at the first fill.", PENDING, ref))
    return out


def extension_to(r: Reader, t: TradeView) -> str | None:
    """The one revised deadline this plan could still get, from the frozen configuration."""
    from ..config import Category, HorizonConfig
    from ..util import iso
    if t.extensions or t.mandatory_flat or not t.anchor_session or t.category == "BENCH":
        return None
    cal, cfg = get_calendar(INSTRUMENTS[t.symbol].calendar), HorizonConfig.model_validate(r.run["config"]["horizons"][t.category])
    s = cal.session_for_label(parse_iso(f"{t.anchor_session}T00:00:00Z").date())
    if s is None:
        return None
    w = extension_window(cal, cfg, plan_dates(cal, Category(t.category), cfg, s))
    return iso(w.review) if w.review and not w.reason else None


def break_even(r: Reader, t: TradeView) -> Decimal | None:
    """Price at which selling the current quantity returns the whole trade to zero, with the last recorded exit cost assumptions."""
    if t.status != "OPEN" or not t.qty or t.net_after_exit is None or not t.exit_price_est or not t.value and not t.exposure:
        return None
    usd_per_price = abs(t.qty) * quote_usd(t)
    if not usd_per_price:
        return None
    fee_rate = D0
    fee = fees_at_exit(t)
    if fee is not None and t.exit_price_est:
        fee_rate = fee / (abs(t.qty) * t.exit_price_est * quote_usd(t))
    need = -t.net_after_exit / (usd_per_price * (1 - fee_rate * (1 if t.direction > 0 else -1)))
    return t.exit_price_est + need * (1 if t.direction > 0 else -1)


def quote_usd(t: TradeView) -> Decimal:
    """USD per unit of quote currency implied by the last mark."""
    if INSTRUMENTS[t.symbol].quote == "JPY":
        return 1 / t.mark if t.mark else D0
    return Decimal(1)


def fees_at_exit(t: TradeView) -> Decimal | None:
    """Estimated exit fee: what remains between the marked result and the liquidation result after the price concession."""
    if t.net is None or t.net_after_exit is None or t.mark is None or not t.exit_price_est:
        return None
    concession = (t.mark - t.exit_price_est) * t.qty * quote_usd(t)
    return max(D0, t.net - t.net_after_exit - concession)


def stop_risk(t: TradeView) -> Decimal | None:
    """Estimated further loss from the total shown if the stop filled at its trigger, selling costs included. None without a stop."""
    if not t.held or not t.stop_price or t.mark is None or t.net is None or t.net_after_exit is None:
        return None
    return max(D0, (t.mark - D(t.stop_price)) * t.qty * quote_usd(t) + t.net - t.net_after_exit)


def forecast_line(r: Reader, f: dict[str, Any] | None, refs: tuple = ()) -> Sentence | None:
    if not f:
        return None
    ref = (("forecast", f["forecast_id"]),)
    if f["status"] != "ISSUED" or f["predicted_return"] is None:
        return Sentence(f"No forecast was made {HORIZON_PHRASE.get(f['horizon'], '')}: {f['detail'].get('abstain_reason', 'not enough information')}.", RECORDED, ref)
    p = D(f["predicted_return"]) * 100
    s = f"The forecast {HORIZON_PHRASE.get(f['horizon'], '')} was a move of {p:+.2f}% from {price(f['reference_price'])}, due {when(f['matures_at'])}."
    if f["score_status"] == "SCORED":
        a = D(f["actual_return"]) * 100
        tail, facts, more = miss_text(r, f)
        s += f" The price actually moved {a:+.2f}%. The direction was {'right' if f['direction_correct'] else 'wrong' if f['direction_correct'] is not None else 'not scored because no move was predicted'}. It {tail}"
        return Sentence(s, RECORDED, ref + more, {"predicted": p, "actual": a} | facts)
    if f["score_status"] == "MISSING":
        return Sentence(s + " No price was available at that time, so it could not be scored.", RECORDED, ref)
    lp = r.last_price(f["symbol"])
    if lp and D(f["reference_price"]):
        m = (lp[0] / D(f["reference_price"]) - 1) * 100
        so_far = "favorable so far" if m * p > 0 else "unfavorable so far" if m * p < 0 else "flat so far"
        s += f" It has not matured. The price has moved {m:+.2f}% up to {when(lp[1])}, which is {so_far}. That is not a result yet."
    return Sentence(s, PENDING, ref, {"predicted": p})


def sizing_line(r: Reader, t: TradeView) -> Sentence | None:
    d = next((x for x in r.decisions(t.id, "ENTER", limit=1)), None)
    if not d or "sizing" not in d["detail"]:
        return None
    z = d["detail"]["sizing"]
    if "notional_usd" not in z:
        return None
    return Sentence(f"{alloc(sleeve_initial(r, t))} allocation, {usd(z['notional_usd'])} used at entry, {usd(z.get('risk_usd', 0))} planned to be at risk at the stop before gaps and extra costs.", RECORDED,
                    (("decision", d["decision_id"]),), {"notional": D(z["notional_usd"])})




CHECK_TEXT = {"edge_clears_costs": "The expected gain covers costs and the uncertainty allowance", "exit_feasible_at_stop": "The position could still be sold at the stop price", "quote_fresh": "The price was fresh",
              "spread_ok": "The gap between buying and selling price was acceptable", "venue_minimum": "The affordable amount reached the venue's minimum"}


def decision_story(d: dict[str, Any]) -> list[Sentence]:
    """What one stored decision looked at, taken or skipped."""
    ref, x = (("decision", d["decision_id"]),), d["detail"]
    act = {"ENTER": "The bot decided to open a trade", "SKIP": "The bot did not trade", "EXIT": "The bot decided to leave", "HOLD": "The bot kept the position", "EXTEND": "The bot extended the exit date",
           "SWITCH": "The bot changed strategy"}.get(d["action"], d["action"])
    out = [Sentence(f"{when(d['known_at'])}, {d['symbol']}, {SHORT_LABEL.get(d['category'] or '', 'all plans').lower()}: {act[:1].lower() + act[1:]}. {d['reason']}", RECORDED, ref)]
    e = x.get("economics")
    if isinstance(e, dict) and e.get("gross_edge_usd") is not None:
        parts = [f"The forecast gain was worth {usd(e['gross_edge_usd'], True)}", f"estimated costs were {usd(e['round_trip_cost_usd'])}"] if e.get("round_trip_cost_usd") is not None else [f"The forecast gain was worth {usd(e['gross_edge_usd'], True)}"]
        if e.get("uncertainty_allowance_usd") is not None:
            parts.append(f"the uncertainty allowance was {usd(e['uncertainty_allowance_usd'])}")
        out.append(Sentence(", ".join(parts) + ".", ESTIMATE, ref))
    for k, ok in (x.get("checks") or {}).items():
        out.append(Sentence(f"{CHECK_TEXT.get(k, k.replace('_', ' '))}: {'yes' if ok else 'no'}.", RECORDED, ref))
    return out


def event_text(e: dict[str, Any]) -> str:
    p, k = e["payload"], e["event"]
    if k == "PLANNED":
        return "Benchmark order planned" if p.get("benchmark") else f"Trade planned, {usd(p.get('reserved_cash') or 0)} reserved, stop at {price(p.get('stop_price'))}"
    if k == "OPENED":
        return "Position opened" if p.get("benchmark") else f"Position opened. Planned exit review fixed at {when(p.get('original_deadline'))}, hard limit {when(p.get('hard_limit'))}"
    if k == "FILL":
        return f"{'Entry' if p['purpose'] == 'entry' else 'Exit'} fill: {p['qty']} at {price(p['price'])}, fee {usd(p['fee_usd'])}"
    if k == "DEADLINE_EXTENDED":
        return f"Exit review moved once from {when(p['from'])} to {when(p['to'])}"
    if k == "EXIT_REQUESTED":
        return f"Exit requested because {exit_reason_text(p['code'])}"
    if k == "CLOSED":
        return f"Closed because {exit_reason_text(p['exit_reason'])}: {usd(p['net_usd'], True)} after all costs" + (", later than planned" if p.get("late") else "")
    if k == "OVERDUE":
        return f"Exit overdue: {p['why']}"
    if k == "ENTRY_NOT_FILLED":
        return f"Entry order did not fill ({p['why'] or p['state']}). The reserved money was released"
    if k == "CORPORATE_ACTION":
        return f"{p['kind'].capitalize()}: {p['amount']}"
    if k == "RESIDUAL_SWEPT":
        return f"Remainder of {p['qty']} sold together with a later order at {price(p['price'])}"
    if k == "FILL_CORRECTED":
        return f"The venue corrected a fill price from {price(p['old_price'])} to {price(p['new_price'])}"
    return k.replace("_", " ").capitalize()

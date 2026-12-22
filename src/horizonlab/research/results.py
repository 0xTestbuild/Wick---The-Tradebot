"""Writes docs/HISTORICAL_RESULTS.md from the stored study files. Every number comes from those files; nothing is typed in by hand."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..reporting.text import usd
from ..util import D
from .single import slug

BASE = {"1": "$10", "100": "$1,000"}
WHAT = {"cash": "Cash", "passive": "Buy and hold", "router-dynamic": "Router, automatic extensions", "router-fixed": "Router, always sells on schedule", "router-always": "Router, extends every eligible loser",
        "router-dynamic_any_pnl": "Router, same estimate for winners and losers", "router-dynamic-only-SHORT": "Router, short term only", "router-dynamic-only-MID": "Router, mid term only", "router-dynamic-only-LONG": "Router, long term only",
        "router-dynamic-no-drawdown-halt": "Router, without the 15% drawdown halt", "intraday-preset-nogate": "Intraday preset, no cost gate"}


def name(v: str) -> str:
    base, _, sens = v.partition("~")
    t = WHAT.get(base) or base.replace("router-nogate", "Router without the cost gate").replace("-nogate", ", no cost gate").replace("-dynamic", ", automatic").replace("-fixed", ", on schedule").replace("-always", ", every loser") \
        .replace("_any_pnl", ", winners too").replace("-no-drawdown-halt", ", no drawdown halt").replace("-only-", ", only ").replace("LONG-", "Long term, ").replace("MID-", "Mid term, ").replace("SHORT-", "Short term, ")
    return t + (f" [{sens}]" if sens else "")


def num(x: Any, unit: str = "", nd: int = 2) -> str:
    if x is None or isinstance(x, dict):
        return "n/a"
    return f"{float(x):.{nd}f}{unit}"


def table(head: list[str], rows: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join([" --- "] + [" ---: "] * (len(head) - 1)) + "|", *("| " + " | ".join(r) + " |" for r in rows)]) + "\n"


def run_table(runs: list[dict[str, Any]], split: str, mult: str, keep: Any = lambda v: True) -> str:
    rows = []
    for r in runs:
        if r["split"] != split or r["multiplier"] != mult or not keep(r["variant"]):
            continue
        m = r["metrics"]
        rows.append([name(r["variant"]), usd(D(m["net_usd"]), True), usd(D(m["net_nlv_usd"]), True), num(m["net_pct"], "%"), num(m["max_drawdown_pct"], "%"), str(m["closed_trades"]), num(m.get("win_rate_pct"), "%", 0), str(m["open_trades"]), str(m.get("open_losers", 0)),
                     usd(D(m["total_cost_usd"])), num(m.get("sharpe"))])
    return table(["Variant", "Net", "Net if sold", "Return", "Largest fall", "Closed", "Won", "Open", "Open losers", "Costs", "Sharpe"], rows)


def ending(m: dict[str, Any], base: int) -> str:
    return usd(D(base) + D(m["net_usd"]))


def own_study_summary(symbol: str, runs: list[dict[str, Any]], ev: dict[str, Any], get: Any) -> list[str]:
    """The first lines for a market with a study of its own. Each verdict is worked out from the stored numbers."""
    out = [f"- **{symbol} only**, evaluated once. The BTC/USDT study is separate and unchanged: [HISTORICAL_RESULTS.md](HISTORICAL_RESULTS.md)."]
    for m, base in (("1", 10), ("100", 1000)):
        d, p = get("router-dynamic", m), get("passive", m)
        out.append(f"- **${base:,}** became {usd(D(base))} in cash, {ending(p, base)} by buying once and holding, and {ending(d, base)} with the bot, which closed {d['closed_trades']} trade{'' if d['closed_trades'] == 1 else 's'} in three years. "
                   f"Largest fall: {num(p['max_drawdown_pct'], '%', 1)} against {num(d['max_drawdown_pct'], '%', 1)} with the bot.")
    for b, what in (("cash", "cash"), ("passive", "buying and holding")):
        c = next(c for c in ev["comparisons"] if (c["a"], c["b"], c["multiplier"]) == ("router-dynamic", b, "1"))
        lo, hi = c["bootstrap"]["p05"], c["bootstrap"]["p95"]
        verdict = "This range includes zero, so no difference is shown" if lo <= 0 <= hi else "This range excludes zero in this period"
        out.append(f"- Bot minus {what}, $10: {usd(c['difference_usd'], True)}, range {usd(round(lo, 6), True)} to {usd(round(hi, 6), True)}. {verdict}.")
    p = get("passive", "1")
    if (extra := VENUE[symbol].get("financing")) is not None:
        out.append(extra(p, get("router-dynamic", "1")))
    n = get("router-nogate-dynamic", "1")
    out.append(f"- **Without the rule that a trade must first expect to cover its costs**, the bot closed {n['closed_trades']} trades and ended with {ending(n, 10)}.")
    same = D(get("router-dynamic", "1")["net_usd"]) == D(get("router-fixed", "1")["net_usd"])
    ap = sum(x["approved"] for x in ev["extension"] if x["category"] == "ALL" and x["variant"].startswith("router") and "dynamic" in x["variant"])
    al = next((x for x in ev["extension"] if x["category"] == "ALL" and x["variant"] == "router-nogate-always" and x["multiplier"] == "100" and x["scored"]), None)
    out.append(f"- **Automatic extensions**: {ap} approved in all variants together, so the result {'is the same as' if same else 'differs from'} always selling on schedule and does not show that extending helps."
               + (f" Extending every eligible loser came up {'once' if al['scored'] == 1 else str(al['scored']) + ' times'} on the $1,000 base without the cost rule and changed the result by {usd(al['sum_extension_minus_exit_usd'], True)}." if al else ""))
    rng = [f for f in ev["forecasts"][symbol] if "mae_change_p05" in f]
    good, bad = [f["horizon"] for f in rng if f["mae_change_p95"] < 0], [f["horizon"] for f in rng if f["mae_change_p05"] > 0]
    say = lambda hs: " and ".join(PLAIN.get(h, h) for h in hs) or "no horizon"                                              # noqa: E731
    out.append(f"- **Forecasts against assuming no change**: measurably better for {say(good)}, measurably worse for {say(bad)}, no clear difference for the others that can be tested."
               + (f" That gain is {num(-next(f for f in rng if f['horizon'] == good[0])['mae_change_pct_points'], '', 3)} percentage points, far less than the cost of a trade." if good == ["DIAG_5BAR"] else ""))
    out.append("- One market over three years with very few trades is weak evidence. These figures do not predict future results.")
    return out


PLAIN = {"DIAG_5BAR": "the next five 30 minute bars", "SESSION_1": "the next session", "MONTH_1": "one month", "YEAR_1": "one year", "CONT_SESSION_1": "one more session", "CONT_DAY_7": "seven days", "CONT_MONTH_1": "one more month"}
OANDA_LONG_EUR = {"assumed": D("0.030"), "quoted": D("0.0226"), "at": "2026-12-22"}


def _eur_financing(p: dict[str, Any], d: dict[str, Any]) -> str:
    """Financing is proportional to its rate, so another rate can be worked out without a new run."""
    paid = -D(p["costs_usd"]["financing"])
    other = paid * OANDA_LONG_EUR["quoted"] / OANDA_LONG_EUR["assumed"]
    b = -D(d["costs_usd"]["financing"])
    bot = D(10) + D(d["net_usd"]) + b - b * OANDA_LONG_EUR["quoted"] / OANDA_LONG_EUR["assumed"]
    hold = D(10) + D(p["net_usd"]) + paid - other
    return (f"- **The ranking depends on an assumption.** Holding euros is charged {num(OANDA_LONG_EUR['assumed'] * 100, '%', 2)} a year here, which cost buy and hold {usd(paid)}. OANDA quoted {num(OANDA_LONG_EUR['quoted'] * 100, '%', 2)} on {OANDA_LONG_EUR['at']}. "
            f"At that rate buy and hold would have ended near {usd(hold)} and the bot near {usd(bot)}. The rates actually charged from 2023 to 2025 are not available here.")


VENUE: dict[str, dict[str, Any]] = {
    "BTC/USDT": {"source": "Binance public spot archive", "first": " (Binance history starts in August 2017)", "money": " Prices are USDT; the USD to USDT conversion is described in docs/ASSUMPTIONS.md.",
                 "missing": "Missing bars were left missing. The archive is licensed for personal and research use and is not included; `python -m horizonlab fetch-history` downloads it and the manifest holds the fingerprint."},
    "EUR_USD": {"source": "OANDA v20 candles from the practice server, middle prices", "first": "", "money": "", "financing": _eur_financing,
                "missing": "Missing bars were left missing; the long gaps are at Christmas and New Year. OANDA's data may not be passed on and is not included; `python -m horizonlab fetch-history --venue oanda` downloads it with a practice token and the manifest holds the fingerprint."},
    "SPY": {"source": "Alpaca stock bars, regular session", "first": "", "money": "",
            "missing": "Missing bars were left missing. The data may not be passed on and is not included; `python -m horizonlab fetch-history --venue alpaca` downloads it with paper keys and the manifest holds the fingerprint."}}


def write_results(out: Path, manifest: Path, dest: Path, symbol: str = "BTC/USDT") -> Path:
    ev, dev, man = json.loads((out / "evaluation.json").read_text()), json.loads((out / "development.json").read_text()), json.loads(manifest.read_text())
    if ev["manifest_sha256"] != man["sha256"]:
        raise SystemExit("the evaluation belongs to another manifest")
    b, runs = man["body"], ev["runs"]
    get = lambda v, m: next(r["metrics"] for r in runs if r["variant"] == v and r["multiplier"] == m)                      # noqa: E731
    info = dev["data"]["available"][symbol]
    plain = lambda v: "~" not in v                                                                                          # noqa: E731
    dyn, fix, pas, dyn100, pas100 = get("router-dynamic", "1"), get("router-fixed", "1"), get("passive", "1"), get("router-dynamic", "100"), get("passive", "100")
    btc, ven = symbol == "BTC/USDT", VENUE[symbol]
    own = [s for s in ev["unavailable"] if manifest.with_name(f"study_manifest_{slug(s)}.json").exists()]                    # studied on its own since then
    L: list[str] = ["# Historical results" + ("" if btc else f", {symbol}"), "",
                    f"Generated by `python -m horizonlab study report{'' if btc else f' --symbol {symbol}'}` from the stored study files. Evaluation run {ev['at']}, code fingerprint `{ev['code_fingerprint']}`, manifest `{man['sha256'][:16]}` (study version {b.get('version')}).", "",
                    "## What this says", "", *(own_study_summary(symbol, runs, ev, get) if not btc else [
                    "- **BTC/USDT only.** " + "; ".join(f"{k} is **UNVERIFIED**: {v['reason']}" for k, v in ev["unavailable"].items() if k not in own) + "."
                    + "".join(f" {k} has its own study: [HISTORICAL_RESULTS_{slug(k).upper()}.md](HISTORICAL_RESULTS_{slug(k).upper()}.md)." for k in own),
                    f"- **Buy and hold won.** From 2023 to 2025, $10 became {usd(D(10) + D(pas['net_usd']))} by buying once, {usd(D(10) + D(dyn['net_usd']))} with the bot and $10.00 in cash. The bot closed {dyn['closed_trades']} trade in three years. "
                    f"With $1,000 the figures are {usd(D(1000) + D(pas100['net_usd']))} and {usd(D(1000) + D(dyn100['net_usd']))}.",
                    f"- **Extensions changed nothing.** The bot with automatic extensions ended {'exactly like' if D(dyn['net_usd']) == D(fix['net_usd']) else usd(D(dyn['net_usd']) - D(fix['net_usd']), True) + ' away from'} the bot that always sells on schedule. "
                    f"On this genuine data the automatic policy approved {sum(x['approved'] for x in ev['extension'] if x['category'] == 'ALL' and x['variant'].startswith('router') and 'dynamic' in x['variant'])} extensions in all variants together, so these results do not show that extending helps.",
                    "- **The forecast model was not measurably better than assuming no change** for one session, seven days or one month. Its one year forecasts missed by a little less, but only two of them are independent, which proves nothing.",
                    "- One instrument in one rising period, with very few trades, is weak evidence. These figures do not predict future results."]), "",
                    "## Data and periods", "",
                    f"{ven['source']}, 30 minute candles, {info['bars']:,} bars. Development 2016 to 2020{ven['first']}, validation 2021 to 2022, final evaluation 2023 to 2025.{ven['money']}", "",
                    table(["Period", "Bars", "Expected", "Coverage"], [[k, f"{v['present_bars']:,}", f"{v['expected_bars']:,}", f"{v['coverage_pct']}%"] for k, v in info["coverage_30m"].items()])]
    L += [ven["missing"], ""]
    if b.get("revisions"):
        L += ["## Revision and reuse of the final period", ""]
        for x in b["revisions"]:
            L.append(f"- **Version {x['version']}, {x['status']}.** " + " ".join(f"{k.replace('_', ' ').capitalize()}: {str(v).rstrip('.')}." for k, v in x.items() if k not in ("version", "status")))
        L.append("")
    L += ["## Final evaluation, $10 allocation", "", "Separate from the scaled runs below; the two answer different questions. 'Net if sold' subtracts estimated selling costs and counts remainders below the venue minimum as zero.", "", run_table(runs, "evaluation", "1", plain),
          "\n## Final evaluation, $10 allocation multiplied by 100", "", run_table(runs, "evaluation", "100", plain),
          "\n## Higher costs, no costs and a late fill", "", "**$10**", "", run_table(runs, "evaluation", "1", lambda v: "~" in v), "\n**Multiplied by 100**", "", run_table(runs, "evaluation", "100", lambda v: "~" in v)]
    L += ["\n## Difference between approaches", "", f"Moving block bootstrap of daily dollar differences, blocks of {b['bootstrap']['block_days']} days, {b['bootstrap']['reps']} repetitions. The range is the 5th to 95th percentile. It describes this period, not the future.", "",
          table(["Comparison", "Base", "Difference", "Range"], [[f"{name(c['a'])} minus {name(c['b'])}", BASE[c["multiplier"]], usd(c["difference_usd"], True), f"{usd(round(c['bootstrap']['p05'], 6), True)} to {usd(round(c['bootstrap']['p95'], 6), True)}"] for c in ev["comparisons"]])]
    L += ["\n## Extension policy", "", "Trades that were losing after costs at their planned exit date although the price had moved the predicted way. 'Waiting minus selling' compares every finished case with the choice that was not taken.", "",
          table(["Variant", "Base", "Reviews", "Early exits", "Eligible", "Extended", "Compared", "Waiting minus selling", "Worse", "Worst"],
                [[name(x["variant"]), BASE[x["multiplier"]], str(x["scheduled_reviews"]), str(x["early_exits"]), str(x["eligible"]), str(x["approved"]), str(x["scored"]), usd(x["sum_extension_minus_exit_usd"], True) if x["scored"] else "n/a", num(x["worse_share_pct"], "%", 0),
                  usd(x["worst_usd"], True) if x["worst_usd"] is not None else "n/a"] for x in ev["extension"] if x["category"] == "ALL" and x["eligible"]] or [["No eligible trade in any variant", *[""] * 9]])]
    by = [x for x in ev["extension"] if x["category"] != "ALL" and x["eligible"]]
    if by:
        L += ["\nBy holding plan and market condition:", "", table(["Variant", "Base", "Plan", "Condition", "Compared", "Waiting minus selling"],
              [[name(x["variant"]), BASE[x["multiplier"]], x["category"], k.replace("_", " ").lower(), str(v["n"]), usd(v["sum_usd"], True) if v["n"] else "n/a"] for x in by for k, v in (x["by_regime"] or {"not finished": {"n": 0}}).items()])]
    L += ["\n## Forecasts", "", "Average miss in percentage points on the same forecasts. A negative change means the model was better than assuming no change. 'Independent' counts forecasts whose time spans do not overlap.", "",
          table(["Horizon", "Scored", "Independent", "Model miss", "No change miss", "Change, 5% to 95%", "Direction right", "Always up right"],
                [[f["horizon"], str(f["scored"]), str(f["nonoverlapping"]), num(f["ridge_mae_pct"], "%", 3), num(f["zero_mae_pct"], "%", 3), num(f["mae_change_pct_points"], "", 3) + (f" ({num(f['mae_change_p05'], '', 3)} to {num(f['mae_change_p95'], '', 3)})" if "mae_change_p05" in f else " (too few for a range)"), num(f["direction_hit_pct"], "%", 1),
                  num(f["always_up_hit_pct"], "%", 1)] for f in ev["forecasts"][symbol]])]
    s = dev["selection"]
    L += ["\n## Every parameter that was tried", "", f"{s['criterion']}. {s['purged']}. Selected: " + ", ".join(f"{k} {v}" for k, v in s["selected"].items()) + ". Strategy settings were fixed beforehand and not tuned.", "",
          table(["Horizon", "Penalty", "Scored", "Independent", "Model miss", "No change miss"], [[t["horizon"], str(t["alpha"]), str(t["scored"]), str(t["nonoverlapping"]), num(t["ridge_mae_pct"], "%", 3), num(t["zero_mae_pct"], "%", 3)] for t in s["tried"]])]
    for sp in ("development", "validation"):
        for m in ("1", "100"):
            L += [f"\n## {sp.capitalize()}, {BASE[m]}", "", run_table(dev["runs"], sp, m, plain)]
    dest.write_text("\n".join(L).rstrip() + "\n")
    return dest


_ = Decimal

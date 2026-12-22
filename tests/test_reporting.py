"""As-of views, briefing, reports and exports. The narrative is checked against separate SQL over the ledger, not against the read model."""
import csv
import io
import json
import re
import sqlite3
from collections import defaultdict
from decimal import Decimal

import pytest
from conftest import START, SYMS, small_configs

from horizonlab.config import ROOT
from horizonlab.db import Store, open_readonly
from horizonlab.engine import register_run
from horizonlab.reporting.briefing import brief, comparisons, cost_section, costs, markdown, money_section, report, snapshot_for
from horizonlab.reporting.export import exports
from horizonlab.reporting.project import project
from horizonlab.reporting.read import CATEGORIES, MARKETS, Reader, last_snapshot, list_runs, periods
from horizonlab.reporting.story import closed_story, forecast_line, open_story, stop_risk, what_exits, why_holding
from horizonlab.reporting.text import ESTIMATE, HYPOTHETICAL, PENDING, amount, exact, usd
from horizonlab.runner import replay
from horizonlab.util import iso, parse_iso, utc

TEXT = json.loads((ROOT / "tests" / "expected" / "briefing.json").read_text())
D = lambda x: Decimal(str(x))          # noqa: E731
RECORD_TABLE = {"run": ("runs", "run_id"), "snapshot": ("snapshots", "snapshot_id"), "trade": ("trades", "trade_id"), "decision": ("decisions", "decision_id"), "forecast": ("forecasts", "forecast_id"),
                "extension review": ("extension_reviews", "review_id"), "extension outcome": ("extension_outcomes", "review_id"), "incident": ("incidents", "incident_id"),
                "reconciliation": ("reconciliations", "seq"), "order": ("orders", "order_id"), "forecast book": ("forecast_books", "book_id")}


def story(path, run) -> str:
    with Reader(path, run) as r:
        return " ".join(s.text for s in closed_story(r, r.real_trades[0]))


def test_required_briefing_texts(small):
    assert story(small, "case3b_extension_fails") == TEXT["case3b"]
    assert story(small, "case3a_extension_succeeds") == TEXT["case3a"]
    assert story(small, "case1_right_direction_losing_trade") == TEXT["case1"]
    assert all(x in story(small, "case3c_extension_denied") for x in TEXT["case3c_must_contain"])
    with Reader(small, "case1_right_direction_losing_trade") as r:
        assert [s.text for s in next(x for x in brief(r) if x.key == "forecasts").lines] == [TEXT["case1_report"]]


@pytest.mark.parametrize("v,text", [("9.98", "$9.98"), ("-0.02", "-$0.02"), ("0", "$0.00"), ("0.0012", "$0.0012"), ("-0.00004567", "-$0.000046"), ("0.00000001", "$0.00000001"), ("1234.5", "$1,234.50"), ("0.0049", "$0.0049")])
def test_small_amounts_keep_their_digits(v, text):
    assert usd(v) == text and D(exact(v).replace("$", "").replace(",", "")) == D(v)


def test_amounts_in_words():
    assert [amount(x) for x in ("0.06", "-0.07", "0.01", "0.42", "0.003")] == ["six cents", "seven cents", "one cent", "$0.42", "$0.0030"]


# --- as-of ----------------------------------------------------------------------------------------------------------------
def test_an_as_of_view_equals_a_run_that_stopped_there(small, market, tmp_path):
    """The strongest leakage check of the reporting layer: nothing recorded later may change what an earlier view says."""
    data, book = market
    stop = utc(2025, 3, 11)
    p = tmp_path / "offline.sqlite"
    st = Store(p, "offline", fast=True)
    book.linked.clear()
    book.persist(st, START, {}, since=START)
    replay(st, small_configs()["small"], "small", data, book, START, stop, experiment="small")
    st.close()
    with Reader(p, "small", iso(stop)) as a, Reader(small, "small", iso(stop)) as b:
        assert len(a.trades) == len(b.trades) > 10 and a.equity == b.equity
        for k, t in a.trades.items():
            assert t.doc == b.trades[k].doc and (t.net, t.net_after_exit, t.qty) == (b.trades[k].net, b.trades[k].net_after_exit, b.trades[k].qty)
        x, y = ([(s.key, l.text) for s in report(r, "daily")[1] if s.key != "compare" for l in s.lines if l.code != "CASH_SHARE_PASSIVE"] for r in (a, b))      # the short database holds no comparison runs
        assert x == y and len(x) > 15
        assert any(t.status == "OPEN" and b.trades[k].closed_at is None for k, t in b.trades.items())


def test_rebuilt_trades_equal_the_engine_state_at_the_end(small):
    c = open_readonly(small)
    for run in ("small", "small-always", "small-x100", "small-passive"):
        with Reader(small, run) as r:
            for row in c.execute("SELECT trade_id, status, doc FROM trades WHERE run_id=?", (run,)):
                d, v = json.loads(row["doc"]), r.trades[row["trade_id"]]
                assert v.status == row["status"]
                for k in ("closed_at", "active_deadline", "original_deadline", "hard_limit", "extensions", "exit_reason", "overdue_since", "opened_at"):
                    assert v.doc[k] == d[k], (row["trade_id"], k)
                for k in ("entry_qty", "exit_qty", "fees_usd", "spread_cost_usd", "slippage_cost_usd", "financing_usd", "dividends_usd"):
                    assert abs(v.dec(k) - D(d[k])) < D("1e-7"), (row["trade_id"], k)


def test_no_table_of_a_view_shows_a_later_row_and_nothing_can_be_written(small):
    at = "2025-02-20T00:00:00Z"
    with Reader(small, "small", at) as r:
        tables = [x[0] for x in r.c.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'")]
        for t in tables:
            cols = [x[1] for x in r.c.execute(f"PRAGMA main.table_info({t})")]
            if "known_at" in cols:
                assert (r.c.execute(f"SELECT MAX(known_at) FROM {t}").fetchone()[0] or "") <= at, t
        for t in ("runs", "trades", "orders", "journal"):
            with pytest.raises(sqlite3.OperationalError):
                r.c.execute(f"DELETE FROM main.{t}")


def test_a_pending_comparison_is_not_shown_before_it_exists(small):
    run = "case3b_extension_fails"
    with Reader(small, run, "2024-03-07T00:00:00Z") as r:                  # extended on the 6th, sold on the 7th
        t = r.real_trades[0]
        assert t.status == "OPEN" and t.extensions == 1 and r.reviews[0]["scored"] is None
        text = " ".join(s.text for x in brief(r, "all") for s in x.lines)
        assert "none has finished yet" in text and "9.91" not in text and "seven cents" not in text
        assert "cannot be moved again" in " ".join(s.text for s in why_holding(r, t)) and "No further extension" in " ".join(s.text for s in what_exits(r, t))


def test_a_yearly_forecast_stays_pending(small):
    with Reader(small, "pending_annual_outcome") as r:
        t = r.real_trades[0]
        f = r.forecast(t.forecast_id)
        s = forecast_line(r, f)
        assert t.category == "LONG" and f["score_status"] is None and s.basis == PENDING
        assert "has not matured" in s.text and "favorable so far" in s.text and "not a result yet" in s.text and "right" not in s.text


# --- narrative against the ledger -------------------------------------------------------------------------------------------
def ledger(c, run, at):
    """Cash and equity from the journal's own movements, without snapshots or the read model."""
    cash = sum((D(r[0]) * (D(1)) for r in c.execute("SELECT amount FROM cash_entries WHERE run_id=? AND known_at<=? AND asset IN ('USD','USDT')", (run, at))), D(0))
    per = defaultdict(lambda: D(0))
    for r in c.execute("SELECT trade_id, amount, usd_rate FROM cash_entries WHERE run_id=? AND known_at<=? AND trade_id IS NOT NULL", (run, at)):
        per[r[0]] += D(r[1]) * D(r[2])
    qty = defaultdict(lambda: D(0))
    for r in c.execute("SELECT trade_id, qty FROM qty_entries WHERE run_id=? AND known_at<=?", (run, at)):
        qty[r[0]] += D(r[1])
    return cash, per, qty


@pytest.mark.parametrize("at", ["2025-01-02T00:00:00Z", "2025-02-01T00:00:00Z", "2025-03-15T00:00:00Z", None])
def test_every_dollar_of_the_money_section_comes_from_the_ledger(small, at):
    c = open_readonly(small)
    with Reader(small, "small", at) as r:
        cash, per, qty = ledger(c, "small", r.at)
        sec = {s.code: s for s in money_section(r, periods(r.run["started_at"], r.at)["today"]).lines}
        whole = sec.get("SPLIT") or sec["ALL_CASH"]
        assert abs(whole.facts["cash"] - cash) < D("1e-6") and usd(cash) in (whole.text + usd(whole.facts["cash"]))
        done = [t for t in r.real_trades if t.status == "CLOSED" and qty[t.id] == 0]
        for t in done:
            assert abs(t.net - per[t.id]) < D("1e-6")
        for s in sec.values():
            stated = {usd(v) for v in s.facts.values()} | {usd(v, True) for v in s.facts.values()} | {"$30", "$10", usd(r.equity)}
            assert set(re.findall(r"[-+]?\$[\d,.]*\d", s.text)) <= stated, s.text


@pytest.mark.parametrize("run,at", [("small", None), ("small", "2025-02-11T00:00:00Z"), ("small-passive", None), ("case1_right_direction_losing_trade", None), ("pending_annual_outcome", None)])
def test_realized_and_open_result_add_up_in_every_period(small, run, at):
    """Realized money is rebuilt from the cash entries: closed trades in full, open trades only their fees and income."""
    c = open_readonly(small)
    with Reader(small, run, at) as r:
        cash = {t: D(v) for t, v in c.execute("SELECT trade_id, SUM(CAST(amount AS REAL)*CAST(usd_rate AS REAL)) FROM cash_entries WHERE run_id=? AND trade_id IS NOT NULL AND known_at<=? GROUP BY 1", (run, r.at))}
        for t in r.real_trades:
            if t.status == "CLOSED" and t.qty == 0:
                assert abs(t.realized - cash[t.id]) < D("1e-6")
        ps = periods(r.run["started_at"], r.at)
        open_result = sum((t.net - t.realized for t in r.real_trades if t.net is not None), D(0))
        assert abs(r.realized(ps["all"]) + open_result - r.money_change(ps["all"])["net"]) < D("1e-6")
        for k in ("today", "mtd", "ytd"):
            rows = c.execute("SELECT trade_id, realized_usd, MAX(known_at) FROM trade_marks WHERE run_id=? AND known_at<=? GROUP BY trade_id", (run, ps[k].start)).fetchall()
            assert abs(r.realized(ps["all"]) - sum((D(x[1]) for x in rows), D(0)) - r.realized(ps[k])) < D("1e-9"), k


def test_costs_say_where_exchange_rates_and_waiting_cash_mattered(small):
    c, seen = open_readonly(small), 0
    for run in ("small", "small-cash", "case3b_extension_fails"):
        with Reader(small, run) as r:
            s = {x.code: x for x in cost_section(r, periods(r.run["started_at"], r.at)["all"]).lines}
            fx = [t for t in r.real_trades if t.symbol in ("EUR_USD", "GBP_USD", "USD_JPY")]
            seen += len(fx)
            assert ("CURRENCY" in s) == bool(fx) and ("NO_COST" in s) == (not r.real_trades)
            if fx:
                assert abs(s["CURRENCY"].facts["fx"] - sum((t.net + t.costs["fees"] + t.costs["spread"] + t.costs["slippage"] - t.costs["financing"] for t in fx), D(0))) < D("1e-9")
            gross = [D(x[0]) - D(x[1]) for x in c.execute("SELECT gross_equity_usd, equity_usd FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' ORDER BY snapshot_id", (run,))]
            k = costs(r)
            assert abs(gross[-1] - (k["fees"] + k["spread"] + k["slippage"] - k["financing"])) < D("1e-6")           # the chart's line before costs
            if "CASH_SHARE" in s:
                xs = [D(a) / D(b) for a, b in c.execute("SELECT exposure_usd, equity_usd FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO'", (run,))]
                assert abs(float(sum(xs) / len(xs)) * 100 - s["CASH_SHARE"].facts["invested"]) < 1e-6
    assert seen > 0                      # otherwise the currency sentence was never tested


def test_open_risk_is_the_distance_to_the_stop(small):
    """The arithmetic is redone from the stored valuation row."""
    c = open_readonly(small)
    with Reader(small, "pending_annual_outcome") as r:
        t = r.real_trades[0]
        m = c.execute("SELECT qty, mark, net_marked_usd, net_nlv_usd FROM trade_marks WHERE run_id=? ORDER BY known_at DESC LIMIT 1", ("pending_annual_outcome",)).fetchone()
        want = (D(m[1]) - D(t.stop_price)) * D(m[0]) + D(m[2]) - D(m[3])
        line = next(s for x in brief(r) for s in x.lines if s.code == "OPEN_RISK")
        assert want > 0 and stop_risk(t) == want == line.facts["risk"] and usd(want) in line.text
    with Reader(small, "small-passive") as r:
        assert all(stop_risk(t) is None for t in r.real_trades)


def all_sections(path, run, at=None):
    with Reader(path, run, at) as r:
        for kind in ("daily", "monthly", "yearly"):
            yield r, report(r, kind)[1]


@pytest.mark.parametrize("run,at", [("small", None), ("small", "2025-02-11T00:00:00Z"), ("small-always", None), ("small-cash", None), ("small-passive", None), ("case3b_extension_fails", None), ("pending_annual_outcome", None)])
def test_every_sentence_links_to_a_record_that_exists_and_was_known(small, run, at):
    c = open_readonly(small)
    n = 0
    for r, secs in all_sections(small, run, at):
        for s in (x for sec in secs for x in sec.lines):
            assert s.refs, s.text
            for kind, rid in s.refs:
                table, col = RECORD_TABLE[kind]
                known = "started_at" if table == "runs" else "book_id" if table == "forecast_books" else "known_at"
                row = c.execute(f"SELECT MIN({known}) FROM {table} WHERE {col}=?", (rid,)).fetchone()
                assert row[0] is not None, (kind, rid)
                if table != "forecast_books":
                    assert row[0] <= r.at, (kind, rid, s.text)
                n += 1
            if s.code.startswith("VS_") or s.code == "WAITING_RESULT":
                assert s.basis == HYPOTHETICAL
            if s.code in ("NLV", "OPEN_RESULT", "session", "month", "year"):
                assert s.basis == ESTIMATE
    assert n > 10


def test_sessions_with_nothing_to_report(small, tmp_path):
    st = Store(tmp_path / "offline.sqlite", "offline")
    register_run(st, small_configs()["small"], "empty", START, experiment=None, manifest={}, rules={}, book_id="none", assumptions={}, fingerprint="x")
    st.close()
    with Reader(tmp_path / "offline.sqlite", "empty") as r:                 # nothing recorded yet
        text = markdown(r, *report(r, "daily"))
        assert "No valuation has been recorded yet" in text and "$0.00" not in text
    with Reader(small, "small-cash") as r:                                  # all cash
        text = " ".join(s.text for x in brief(r) for s in x.lines)
        assert "All of it is in cash." in text and "never trades" in text and "There is no open position" in text
        assert all(x["base"] == x["down"] == x["up"] == D(30) for x in project(r))
    with Reader(small, "small", "2025-05-18T00:00:00Z") as r:               # two days after the last record: crypto is stale, closed markets are not
        assert {f["symbol"]: f["status"] for f in r.feeds} == {"SPY": "MARKET CLOSED", "BTC/USDT": "STALE", "EUR_USD": "MARKET CLOSED"}
        assert "The price of BTC/USDT was old or missing" in " ".join(s.text for x in brief(r) for s in x.lines)


def test_a_half_filled_entry_is_described_as_such(small):
    c = open_readonly(small)
    two = c.execute("SELECT order_id, MIN(known_at) a, MAX(known_at) b, COUNT(*) n FROM fills WHERE run_id='small' GROUP BY order_id HAVING n=2 AND a<b LIMIT 1").fetchone()
    with Reader(small, "small", two["a"]) as r:
        o = next(o for o in r.orders if o["order_id"] == two["order_id"])
        assert D(0) < D(o["doc"]["filled_qty"]) < D(o["doc"]["qty"])
        text = " ".join(s.text for x in brief(r) for s in x.lines)
        assert f"{o['doc']['filled_qty']} of {o['doc']['qty']}; the rest is still waiting" in text
        t = r.trades[o["trade_id"]]
        assert "has no result yet" in open_story(r, t)[0].text and t.net is None
    with Reader(small, "small", two["b"]) as r:
        assert r.trades[o["trade_id"]].entry_qty == o["doc"]["qty"]


# --- filters and periods -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("at", ["2025-01-07T00:00:00Z", "2025-02-01T00:00:00Z", "2025-04-01T00:00:00Z", None])
@pytest.mark.parametrize("key", ["today", "mtd", "ytd", "all"])
def test_books_add_up_to_the_portfolio(small, at, key):
    for run in ("small", "small-passive", "small-x100"):
        with Reader(small, run, at) as r:
            g = r.grid(periods(r.run["started_at"], r.at)[key])
            assert abs(g["unassigned_net"]) < D("1e-6") and abs(g["unassigned_value"]) < D("1e-6")
            assert abs(sum(x["value"] for x in g["cells"].values()) + g["cash"] - r.equity) < D("1e-6")


def test_reporting_day_is_not_the_holding_plan(small):
    """A yearly plan that ends early is still a yearly plan in the report of the day it closed."""
    with Reader(small, "small") as r:
        t = next(t for t in r.real_trades if t.category == "LONG" and t.status == "CLOSED")
        day = t.closed_at[:10]
    with Reader(small, "small", snapshot_for(small, "small", "daily", day)) as r:
        p = periods(r.run["started_at"], r.at)["today"]
        assert p.start[:10] == day
        g = r.grid(p)
        cell = g["cells"][(r.trades[t.id].market, "LONG")]
        assert cell["closed"] == 1 and r.trades[t.id].category == "LONG" and r.trades[t.id].original_deadline > r.at
        assert g["cells"][(r.trades[t.id].market, "SHORT")]["closed"] == sum(1 for x in r.real_trades if x.category == "SHORT" and x.market == t.market and x.closed_at and p.start < x.closed_at <= p.end)
        only = [x for x in r.real_trades if x.category == "LONG"]
        f = r.grid(p, only)
        assert f["cells"][(t.market, "LONG")]["net"] == cell["net"] and all(f["cells"][(m, c)]["net"] == 0 for m in MARKETS for c in CATEGORIES if c != "LONG")


def test_simple_alternatives_are_named_when_they_did_better(small):
    with Reader(small, "small") as r:
        cs = {c["kind"]: c for c in comparisons(r)}
        assert set(cs) == {"cash", "passive", "policy:fixed", "policy:always"} and all(c["comparable"] for c in cs.values())      # x100 has other money and is never compared
        text = {s.code: s.text for x in brief(r) for s in x.lines}
        for k, c in cs.items():
            d = c["equity"] - r.equity
            assert (f"{usd(abs(d))} {'more' if d > 0 else 'less'} than this run" if d else "the same as this run") in text[f"VS_{k}"]
        assert usd(D(30)) in text["VS_cash"]


def test_projection_treats_unowned_assets_as_zero_and_uses_one_date(small):
    with Reader(small, "small") as r:
        for x in project(r):
            assert x["down"] <= x["base"] <= x["up"]
            for row in x["rows"]:
                assert row["owned"] or (row["down"] == row["base"] == row["up"] == 0)
            assert parse_iso(x["end"]) > parse_iso(r.at)
            assert abs(x["base"] - r.equity - sum(row["base"] for row in x["rows"])) < D("1e-12")


# --- exports -------------------------------------------------------------------------------------------------------------------
def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize("at", [None, "2025-02-11T00:00:00Z"])
def test_exports_reconcile_to_the_filtered_snapshot(small, at):
    with Reader(small, "small", at) as r:
        p = periods(r.run["started_at"], r.at)["all"]
        for flt in ({}, {"category": ["SHORT"]}, {"symbol": ["BTC/USDT"]}, {"category": ["LONG"], "symbol": ["SPY"]}):
            ts = [t for t in r.trades.values() if all(t.doc[k] in v for k, v in flt.items())]
            e = {k: rows(v) for k, v in exports(r, p, ts, flt).items()}
            s = e["snapshot.csv"][0]
            inside = sum(D(t["net_usd"] or 0) for t in e["trades.csv"])
            assert inside == D(s["trades_net_usd"])
            assert abs(D(s["starting_money_usd"]) + inside + D(s["trades_outside_export_net_usd"]) + D(s["unassigned_usd"]) - D(s["equity_usd"])) < D("1e-7")
            assert abs(sum((-D(c["amount_usd"]) for c in e["costs.csv"] if c["kind"] in ("fee", "spread", "slippage")), D(0)) - sum((D(t["fees_usd"]) + D(t["spread_cost_usd"]) + D(t["slippage_cost_usd"]) for t in e["trades.csv"]), D(0))) < D("1e-6")
            for name, key in (("trades.csv", "trade_id"), ("decisions.csv", "decision_id"), ("forecast_scores.csv", "forecast_id"), ("extensions.csv", "review_id"), ("costs.csv", "cost_id")):
                ids = [x[key] for x in e[name]]
                assert len(ids) == len(set(ids)), name
            for t in e["trades.csv"]:
                if t["net_usd"]:
                    parts = D(t["price_result_usd"]) - D(t["fees_usd"]) - D(t["spread_cost_usd"]) - D(t["slippage_cost_usd"]) + D(t["financing_usd"]) + D(t["dividends_usd"])
                    assert abs(parts - D(t["net_usd"])) < D("1e-7")
        assert all(x["at_utc"] <= r.at for x in rows(exports(r, p)["decisions.csv"]))


def test_run_list_shows_what_is_real_and_what_is_a_comparison(small):
    runs = {x["run_id"]: x for x in list_runs(small)}
    assert runs["small-cash"]["is_comparison"] and not runs["small"]["is_comparison"] and all(x["synthetic"] for x in runs.values())
    assert last_snapshot(small, "small") == "2025-05-15T21:30:00Z" and set(small_configs()) <= set(runs) and SYMS


# --- the private web page ----------------------------------------------------------------------------------------------------
def test_webdata_shows_the_ledger_and_refuses_secrets(small, tmp_path, monkeypatch):
    from horizonlab.reporting import webdata
    d = webdata.write_webdata(small, "small", tmp_path / "x.json")
    assert json.loads((tmp_path / "x.json").read_text())["total"] == d["total"]
    with Reader(small, "small") as r:
        assert d["total"]["text"] == usd(r.equity) and d["synthetic"] is True and len(d["trades"]) == len(r.real_trades)
        assert D(str(d["series"]["run"][-1][1])) == D(r.now["equity_usd"]).quantize(D("0.0001")) and len(d["series"]["run"]) <= webdata.MAX_POINTS
    for bad in ("101-001-1234567-001", "ab" * 16 + "-" + "cd" * 16):
        monkeypatch.setattr(webdata, "webdata", lambda r, bad=bad: {"label": bad})
        with pytest.raises(SystemExit, match="Refused"):
            webdata.write_webdata(small, "small", tmp_path / "y.json")
    assert not (tmp_path / "y.json").exists()

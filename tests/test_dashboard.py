"""The dashboard through its normal entry point: views, filters, drill-downs, looking back, and proof that it only reads."""
import hashlib
import os
import re
import socket
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fakes import FakeExchange, SteppingClock
from streamlit.testing.v1 import AppTest

from horizonlab import cli
from horizonlab.reporting.read import Reader, periods
from horizonlab.reporting.text import usd
from horizonlab.util import D, iso
from test_paper_runner import CASES, Script, begin, drive, runner

APP = str(Path(cli.__file__).parent / "dashboard" / "app.py")
VIEWS = ["Overview", "Daily, monthly, yearly", "Trade details", "Extension review", "Forecasts", "Performance and costs", "Calendar and operations"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the dashboard tried to open a network connection")
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def home(small, monkeypatch):
    monkeypatch.setenv("HORIZONLAB_HOME", str(small.parent))
    return small


def app(**query) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in query.items():
        at.query_params[k] = v
    return ok(at.run())


def ok(at: AppTest) -> AppTest:
    assert not at.exception, [e.value for e in at.exception]
    return at


def words(at: AppTest) -> str:
    out = []
    for kind in ("html", "markdown", "caption", "info", "success", "warning", "subheader", "header"):
        out += [str(getattr(x, "value", "") or getattr(x.proto, "body", "")) for x in at.get(kind)]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(out)))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_every_view_opens_for_every_kind_of_run_and_writes_nothing(home):
    before = digest(home)
    for run in ("small", "small-cash", "small-passive", "case3b_extension_fails", "pending_annual_outcome"):
        at = app(run=run)
        assert at.header[0].value == "What happened to my money?"
        for v in VIEWS[1:]:
            ok(at.sidebar.radio(key="view").set_value(v).run())
        at.sidebar.button(key="refresh").click().run()
    assert digest(home) == before
    assert not [p for p in home.parent.iterdir() if p.suffix not in (".sqlite",) and not p.name.endswith(("-wal", "-shm"))]


def test_overview_shows_ledger_amounts(home):
    at = app(run="small")
    with Reader(home, "small") as r:
        ps = periods(r.run["started_at"], r.at)
        assert [m.value for m in at.metric[:3]] == [usd(D(r.now["nlv_usd"])), usd(r.equity), usd(r.money_change(ps["today"])["net"], True)]
        for label, key in (("Today", "today"), ("Month to date", "mtd"), ("Year to date", "ytd"), ("Since the start", "all")):
            at.segmented_control(key="overview_period").set_value(label)
            ok(at.run())
            assert [at.metric[2].value, at.metric[3].value] == [usd(r.money_change(ps[key])["net"], True), usd(r.realized(ps[key]), True)], label
            assert "Were the forecasts right?" in words(at)
    t = words(at)
    assert "Offline demo" in t and "Invented prices" in t and "Santo Domingo" in t and "UTC" in t
    assert "Keeping everything in cash would have left" in t and "Buying once and holding would have left" in t


def test_period_and_plan_filters_are_separate_and_the_portfolio_total_stays(home):
    at = app(run="small", view="Daily, monthly, yearly")
    with Reader(home, "small") as r:
        total, n = usd(r.equity), len(r.trades)
        short = [t for t in r.trades.values() if t.category == "SHORT"]
        ps = periods(r.run["started_at"], r.at)
        g = r.grid(ps["all"], [t for t in short if t.status in ("OPEN", "CLOSED")])
    assert f"Trades ({n})" in words(at)
    ok(at.multiselect(key="f_category").select("SHORT").run())
    t = words(at)
    assert f"Trades ({len(short)})" in t and "Trades hidden by the filters" in t and usd(g["trade_net"], True) in t
    assert re.search(r"Whole portfolio .*?" + re.escape(total), t)
    ok(at.button_group(key="books_period").set_value("Today").run())
    t = words(at)
    assert f"Trades ({len(short)})" in t and re.search(r"Whole portfolio .*?" + re.escape(total), t)          # the period changes results, not which plan a trade has


def test_grid_cells_can_be_clicked_and_agree_with_the_ledger(home):
    from horizonlab.config import INSTRUMENTS
    from horizonlab.db import open_readonly
    at = app(run="small", view="Daily, monthly, yearly")
    c = open_readonly(home)
    with Reader(home, "small") as r:
        trades = list(r.trades.values())
        t = next(t for t in trades if t.status in ("OPEN", "CLOSED"))
        g, wait = r.grid(periods(r.run["started_at"], r.at)["all"]), r.pending_forecasts()
        for k, hz in (("SHORT", ("SESSION_1", "DIAG_5BAR")), ("MID", ("MONTH_1", "MONTH_1")), ("LONG", ("YEAR_1", "YEAR_1"))):
            n = c.execute("SELECT COUNT(*) FROM forecasts WHERE book_id=? AND model='ridge' AND status='ISSUED' AND horizon IN (?,?) AND matures_at>? AND known_at<=?", (r.run["book_id"], *hz, r.at, r.at)).fetchone()[0]
            assert n == sum(v for (_, c2), v in wait.items() if c2 == k), k
        assert sum(wait.values()) > 0
        for (m, k), x in g["cells"].items():
            held = [y for y in trades if y.held and y.market == m and y.category == k]
            assert x["next"] == min((y.active_deadline for y in held if y.active_deadline), default=None)
            cost = sum((D(q) * D(p) for y in held if INSTRUMENTS[y.symbol].quote != "JPY" for q, p in c.execute("SELECT f.qty, f.price FROM fills f JOIN (SELECT DISTINCT order_id, trade_id FROM orders) o USING(order_id) WHERE o.trade_id=? AND f.side='BUY'", (y.id,))), D(0))
            if held and all(y.direction > 0 and INSTRUMENTS[y.symbol].quote != "JPY" and y.dec("exit_qty") == 0 for y in held):
                assert abs(x["committed"] - cost) < D("1e-6")
    ok(at.button(key=f"cell_{t.market}_{t.category}").click().run())
    n = sum(x.market == t.market and x.category == t.category for x in trades)
    assert f"Trades ({n})" in words(at) and at.multiselect(key="f_category").value == [t.category]
    ok(at.button(key="cell_all").click().run())
    assert f"Trades ({len(trades)})" in words(at) and at.multiselect(key="f_market").value == []


def test_trade_drill_down_by_link(home):
    at = app(run="case3b_extension_fails", view="Trade details", trade="case3b_extension_fails:T0001")
    t = words(at)
    assert "Selling then was estimated to leave $9.98 of your $10 after fees." in t and "waiting cost seven cents compared with the scheduled exit" in t
    assert "You are not. It was closed" in t
    assert "No comparison is made here. Waiting was not an option at this review" in t          # the second review is not reported as pending


@pytest.mark.parametrize("kind", ["run", "snapshot", "decision", "forecast", "extension review", "extension outcome", "reconciliation", "forecast book"])
def test_every_kind_of_record_link_opens(home, kind):
    with Reader(home, "case3b_extension_fails") as r:
        rid = {"run": r.run_id, "snapshot": r.now["snapshot_id"], "decision": r.real_trades[0].decision_id, "forecast": r.real_trades[0].forecast_id, "extension review": r.reviews[0]["review_id"],
               "extension outcome": r.reviews[0]["review_id"], "reconciliation": str(r.last_reconciliation["seq"]), "forecast book": r.run["book_id"]}[kind]
    at = app(run="case3b_extension_fails", view="Record", kind=kind, id=str(rid))
    assert at.header[0].value == f"Record: {kind}" and at.json and not at.warning and not at.error


def test_looking_back_shows_only_what_was_known(home):
    with Reader(home, "small") as r:
        day = date.fromisoformat(r.portfolio[len(r.portfolio) // 2]["known_at"][:10])
        later = [t.short_id for t in r.trades.values() if t.doc.get("planned_at", t.opened_at or "") and (t.opened_at or "") > f"{day + timedelta(days=1)}T00:00:01"]
    at = app(run="small")
    ok(at.sidebar.toggle(key="look_back").set_value(True).run())
    ok(at.sidebar.date_input(key="look_day").set_value(day).run())
    assert "Looking back" in words(at)
    seen = ""
    for v in VIEWS:
        seen += words(ok(at.sidebar.radio(key="view").set_value(v).run()))
    stamps = {x for x in re.findall(r"As of (\d{4}-\d\d-\d\d)", seen)}
    assert stamps and max(stamps) <= str(day) and later
    assert not [x for x in later if re.search(rf"\b{x}\b", seen)]


def test_a_time_between_two_valuations_uses_the_earlier_one(home):
    with Reader(home, "small") as r:
        at0 = r.portfolio[40]["known_at"]
    t = words(app(run="small", at=at0[:11] + "13:07:00Z"))
    assert "old or missing" not in t and f"({at0[:16].replace('T', ' ')} UTC)" in t


def test_no_database_and_no_valuation_are_explained(tmp_path, monkeypatch):
    monkeypatch.setenv("HORIZONLAB_HOME", str(tmp_path))
    at = app()
    assert "nothing to show yet" in at.info[0].value and at.code[0].value == "python -m horizonlab demo"


def test_refreshing_a_paper_account_sends_nothing_to_the_broker(tmp_path, monkeypatch):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=2))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    begin(r, Script(px), review + timedelta(days=1))
    drive(r, clock, review + timedelta(minutes=2), step=60)
    monkeypatch.setenv("HORIZONLAB_HOME", str(tmp_path))
    orders, calls, rows = dict(ex.orders), len(ex.requests), r.eng.store.one("SELECT COUNT(*) FROM order_events")[0]
    at = app()
    for v in VIEWS:
        ok(at.sidebar.radio(key="view").set_value(v).run())
        at.sidebar.button(key="refresh").click().run()
    assert "Paper, no real money" in words(at)
    assert len(ex.requests) == calls and ex.orders == orders and r.eng.store.one("SELECT COUNT(*) FROM order_events")[0] == rows
    r.stop("test")
    assert iso(clock.now())


def test_dashboard_code_cannot_reach_brokers_or_the_engine():
    code = ("import sys; import horizonlab.dashboard.views, horizonlab.reporting.export; "
            "bad=[m for m in sys.modules if m.startswith('horizonlab.') and m.split('.')[1] in ('adapters','engine','simbroker','runner','orders','risk','demo','cli')] + [m for m in ('ccxt','alpaca','anthropic','openai') if m in sys.modules]; print(bad)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=os.environ | {"PYTHONPATH": str(cli.ROOT / "src")}, timeout=60)
    assert out.stdout.strip() == "[]", out.stdout + out.stderr[-800:]


def test_dashboard_process_gets_no_credentials(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(cli.os, "execve", lambda exe, cmd, env: seen.update(env=env, cmd=cmd))
    monkeypatch.setattr(cli.os, "chdir", lambda p: None)
    monkeypatch.setattr(cli.subprocess, "call", lambda *a, **k: 0)
    for k in ("ALPACA_PAPER_KEY_ID", "OANDA_LIVE_TOKEN", "BINANCE_TESTNET_SECRET", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIVE_TRADING"):
        monkeypatch.setenv(k, "x")
    cli.main(["--home", str(tmp_path), "dashboard"])
    assert not [k for k in seen["env"] if k.startswith(("ALPACA", "OANDA", "BINANCE", "OPENAI", "ANTHROPIC", "LIVE"))] and "localhost" in seen["cmd"]


def test_acceptance_case_1_is_told_completely(home):
    """Every number the owner needs for the right-direction, losing trade. The values come from the hand written fixture."""
    import json
    from horizonlab.config import ROOT
    x = json.loads((ROOT / "tests" / "expected" / "acceptance.json").read_text())["case1"]
    run = "case1_right_direction_losing_trade"
    t = words(app(db="offline", run=run, view="Trade details", trade=f"{run}:T0001"))
    for part in ("a move of +2.00%", "actually moved +3.00%", "The direction was right", "missed by 1.00 percentage points", "no change would have missed by 3.00", "sold early", "lost $0.04 and costs took another $0.02", f"$10 became ${x['cash']}"):
        assert part in t, part
    m = {e.label: e.value for e in app(db="offline", run=run, view="Trade details", trade=f"{run}:T0001").metric}
    assert m["Result of the whole trade"] == usd(x["net"], True) and m["Price movement alone"] == usd(x["gross"], True) and m["Costs"] == usd(x["fees"])
    o = words(app(db="offline", run=run))
    assert "costs took another $0.02" in o and "Nothing. There is no open position." in o
    tables = [d.value for d in app(db="offline", run=run, view="Forecasts").dataframe]
    row = next(d for d in tables if "No change miss" in d and "Target" in d).iloc[0]
    assert [round(float(row[c]), 6) for c in ("Target", "Forecast", "Actual", "Miss", "No change miss")] == [102, 100 * float(x["forecast_gain"]), 100 * float(x["actual_gain"]), 100 * float(x["abs_error"]), 100 * float(x["baseline_abs_error"])]
    ev = next(d for d in tables if "Independent" in d).iloc[0]
    assert (round(ev["Model miss"], 6), round(ev["No change miss"], 6), ev["Evidence"]) == (1, 3, "too little")


def test_a_pending_forecast_shows_a_provisional_move_and_no_result(home):
    d = next(x.value for x in app(db="offline", run="pending_annual_outcome", view="Forecasts").dataframe if "So far, not final" in x.value)
    assert d.iloc[0]["State"] == "pending" and round(d.iloc[0]["So far, not final"], 2) == 6.15 and all(d[c].isna().all() for c in ("Actual", "Miss", "No change miss"))


@pytest.mark.parametrize("branch,later,added", [("case3a_extension_succeeds", "+$0.06", "+$0.08"), ("case3b_extension_fails", "-$0.09", "-$0.07")])
def test_extension_review_shows_the_same_decision_and_its_own_ending(home, branch, later, added):
    """Acceptance cases 2 and 3: every amount of the decision, the date it compares with, and the loss of branch B."""
    t = words(app(db="offline", run=branch, view="Extension review"))
    for part in ("Later date compared 2024-03-07 16:30 Santo Domingo (15:30 New York)", "Extra time 1.0 days", "Result if sold now -$0.02", "Expected result if held +$0.06", "Difference from waiting +$0.08",
                 "Deduction for past forecast errors -$0.02", "Left after the deduction +$0.06", "Needed at least $0.01", "Break-even price 90.400", "Past errors used 30 (needs 30)", "All 10 safety rules allowed it",
                 f"Waited for the later date (what the bot did) {later}", f"Waiting added {added}", "Sold at the original date -$0.02", "No other trade was refused for lack of money"):
        assert part in t, part


def test_missed_trades_while_waiting_are_counted_from_decisions(home):
    from horizonlab.dashboard.views import missed_while_waiting
    from horizonlab.db import open_readonly
    c, n = open_readonly(home), 0
    with Reader(home, "small-always") as r:
        for v in (v for v in r.reviews if v["outcome"] == "approved"):
            t, s = r.trades[v["trade_id"]], missed_while_waiting(r, v)
            want = [x for x in c.execute("SELECT known_at FROM decisions WHERE run_id='small-always' AND sleeve_id=? AND reason_code='CAPITAL_OCCUPIED'", (t.doc["sleeve_id"],)) if v["known_at"] < x[0] <= (t.closed_at or r.at)]
            assert s.facts["missed"] == len(want)
            n += 1
    assert n > 0

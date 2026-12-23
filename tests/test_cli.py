"""Commands as a user runs them. No key, no network."""
import csv
import json
import socket
from datetime import timedelta

import pytest
from fakes import FakeExchange, SteppingClock

from horizonlab import cli
from horizonlab.adapters.paper import NotReady
from horizonlab.db import open_readonly
from horizonlab.util import D
from test_paper_runner import CASES, Script, begin, drive, runner

SMALL = """label = "test config"
profile = "per_instrument_10"
symbols = ["SPY"]
synthetic = true
mode = "offline"
seed = 5
entry_gate = false
"""


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    def refuse(*a, **k):
        raise OSError("no network in tests")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.chdir(tmp_path)                      # no .env
    for k in ("ALPACA_PAPER_KEY_ID", "OANDA_PRACTICE_TOKEN", "BINANCE_TESTNET_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def run(tmp_path, *a):
    return cli.main(["--home", str(tmp_path / "home"), *a])


def test_replay_report_export_audit_and_backup(tmp_path, capsys):
    (tmp_path / "c.toml").write_text(SMALL)
    assert run(tmp_path, "replay", "--config", str(tmp_path / "c.toml"), "--start", "2025-01-01T12:00:00Z", "--end", "2025-03-14T21:30:00Z", "--run-id", "r1") == 0
    db = str(tmp_path / "home" / "my_offline.sqlite")
    with pytest.raises(SystemExit, match="append only"):
        run(tmp_path, "replay", "--config", str(tmp_path / "c.toml"), "--run-id", "r1")
    assert run(tmp_path, "report", "--db", db, "--kind", "monthly", "--date", "2025-02", "--out", str(tmp_path / "r.md")) == 0
    text = (tmp_path / "r.md").read_text()
    assert "Synthetic" in text and "test config" in text
    assert run(tmp_path, "export", "--db", db, "--out", str(tmp_path / "x"), "--category", "SHORT") == 0
    rows = list(csv.DictReader((tmp_path / "x" / "trades.csv").open()))
    assert rows and {r["category"] for r in rows} == {"SHORT"}
    assert run(tmp_path, "audit", "--db", db) == 0 and "no problems" in capsys.readouterr().out
    (tmp_path / "home" / "my_offline.sqlite").rename(tmp_path / "home" / "offline.sqlite")
    assert run(tmp_path, "backup", "--mode", "offline", "--to", str(tmp_path / "b.sqlite")) == 0
    assert open_readonly(tmp_path / "b.sqlite").execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    with pytest.raises(SystemExit, match="exists already"):
        run(tmp_path, "backup", "--mode", "offline", "--to", str(tmp_path / "b.sqlite"))


def test_policy_comparison_uses_the_same_data_for_all(tmp_path, capsys):
    (tmp_path / "c.toml").write_text(SMALL)
    assert run(tmp_path, "policy-compare", "--config", str(tmp_path / "c.toml"), "--start", "2025-01-01T12:00:00Z", "--end", "2025-02-28T21:30:00Z", "--run-id", "p") == 0
    out = capsys.readouterr().out
    assert "SYNTHETIC PRICES" in out and all(f"\n{p}" in out for p in ("dynamic", "fixed", "always", "dynamic_any_pnl", "cash", "passive"))
    c = open_readonly(tmp_path / "home" / "my_offline.sqlite")
    assert len({r[0] for r in c.execute("SELECT book_id FROM runs")}) == 1 and c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 6


def test_genuine_data_is_never_replaced_by_synthetic(tmp_path, capsys):
    (tmp_path / "c.toml").write_text(SMALL)
    with pytest.raises(SystemExit, match="no data"):
        run(tmp_path, "replay", "--config", str(tmp_path / "c.toml"), "--genuine")
    assert "nothing is generated in its place" in capsys.readouterr().out


def test_scenarios_print_the_required_briefing(tmp_path, capsys):
    assert run(tmp_path, "scenarios", "case3b_extension_fails") == 0
    assert ("Short term trade closed. Synthetic replay. At the original deadline, the price had risen as predicted. Selling then was estimated to leave $9.98 of your $10 after fees. The bot extended once because its estimate, "
            "after an uncertainty deduction, favored holding by six cents. The later sale left $9.91. In this replay, waiting cost seven cents compared with the scheduled exit. This position is now closed.") in capsys.readouterr().out


@pytest.mark.parametrize("venue", ["alpaca", "binance", "oanda"])
def test_missing_credentials_are_recorded_as_unverified(tmp_path, capsys, venue):
    assert run(tmp_path, "paper", venue, "--check") == 2
    f = next((tmp_path / "home" / "verification").glob("*.json"))
    assert json.loads(f.read_text())["status"] == "UNVERIFIED" and "UNVERIFIED" in capsys.readouterr().out


@pytest.mark.parametrize("venue", ["alpaca", "oanda", "binance"])
def test_history_without_access_is_unverified(tmp_path, capsys, venue):
    assert run(tmp_path, "fetch-history", "--venue", venue, "--start", "2025-01-01", "--end", "2025-01-31") == 2
    assert "UNVERIFIED" in capsys.readouterr().out


@pytest.mark.parametrize("venue", ["alpaca", "binance", "oanda"])
def test_live_is_refused_even_with_every_switch_set(tmp_path, capsys, monkeypatch, venue):
    monkeypatch.setenv("LIVE_TRADING", "true")
    monkeypatch.setenv("CONFIRM_LIVE_TRADING", "I_ACCEPT_RISK")
    assert run(tmp_path, "live", venue) == 3
    out = capsys.readouterr().out
    assert "refused" in out and "disabled in this release" in out and "live credentials are missing" in out and "Nothing was sent" in out


def test_report_without_a_model_still_works(tmp_path, small, capsys, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    assert run(tmp_path, "report", "--db", str(small), "--run", "small", "--reword") == 0
    assert "What happened to my money?" in capsys.readouterr().out


def test_demo_audit_finds_nothing_in_a_mixed_database(small, capsys):
    assert cli.run_audit(small) == 0


def test_review_and_drawdown_are_released_only_by_an_audited_action(tmp_path):
    sym, px, review = CASES["alpaca"]
    clock = SteppingClock(review - timedelta(minutes=20))
    ex = FakeExchange(clock, px)
    r = runner("alpaca", tmp_path, ex, clock)
    eng = begin(r, Script(px), review + timedelta(days=1))
    ex.place("somebody-else", sym, "BUY", D(2), None)
    drive(r, clock, review - timedelta(minutes=15), step=60)
    assert eng.blocked
    r.stop("test")
    ex.pos.clear()
    ex.orders.clear()
    again = runner("alpaca", tmp_path, ex, clock)
    msg = cli.admin(again, "clear-review", "UNKNOWN_ACTIVITY", "owner", "the other order was mine and is gone")
    assert "cleared by owner" in msg and not msg.startswith("0 ")
    third = runner("alpaca", tmp_path, ex, clock)
    assert "no drawdown halt" in cli.admin(third, "reset-drawdown", "SPY", "owner", "test")
    with pytest.raises(ValueError, match="unknown allocation"):
        cli.admin(runner("alpaca", tmp_path, ex, clock), "reset-drawdown", "NOPE", "owner", "test")
    c = open_readonly(tmp_path / "paper.sqlite")
    ev = [json.loads(x[0]) for x in c.execute("SELECT payload FROM journal WHERE event_type='REVIEW_CLEARED'")]
    assert ev and ev[0]["operator"] == "owner"
    assert NotReady


@pytest.mark.parametrize("venue,args,run_id,budget", [
    ("oanda", (), "paper-oanda-1000", 1000), ("oanda", ("--budget", "10"), "paper-oanda", 10), ("alpaca", (), "paper-alpaca", 10), ("binance", (), "paper-binance", 10)])
def test_amount_per_instrument_of_a_paper_run(tmp_path, monkeypatch, venue, args, run_id, budget):
    from horizonlab.adapters import paper
    seen = {}

    class Runner:
        def __init__(self, v, home, **kw):
            seen.update(kw)

        def run(self, minutes):
            return {}
    monkeypatch.setattr(paper, "connect", lambda *a, **k: None)
    monkeypatch.setattr(paper, "PaperRunner", Runner)
    assert run(tmp_path, "paper", venue, *args) == 0
    assert (seen["run_id"], seen["budget_usd"]) == (run_id, budget)


@pytest.mark.parametrize("amount", ["0", "-5", "NaN", "Infinity", "ten"])
def test_amount_must_be_positive(tmp_path, amount):
    with pytest.raises(SystemExit):
        run(tmp_path, "paper", "oanda", "--budget", amount)

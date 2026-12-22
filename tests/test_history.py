"""Historical retrieval for the venues that need an account, against the mock exchange. Not a venue verification."""
import json
from datetime import timedelta
from decimal import Decimal

import pytest
import requests
from fakes import FakeExchange, SteppingClock

from horizonlab.adapters.alpaca import Alpaca
from horizonlab.adapters.history import fetch
from horizonlab.adapters.oanda import Oanda
from horizonlab.config import ROOT
from horizonlab.data.cache import ParquetCache
from horizonlab.research.study import load_other, prepare
from horizonlab.util import epoch, utc

NOW = utc(2024, 6, 12, 22, 0)


def test_spy_history_drops_extended_hours_is_incremental_and_feeds_the_study(tmp_path):
    clock, cache = SteppingClock(NOW), ParquetCache(tmp_path)
    ex = FakeExchange(clock, "500")
    ex.extended_hours = [epoch(utc(2024, 6, 10, 12)), epoch(utc(2024, 6, 10, 21))]          # 08:00 and 17:00 New York
    ex.corporate = {"cash_dividends": [{"ex_date": "2024-06-11", "rate": 1.75, "payable_date": "2024-07-31"}], "forward_splits": [{"ex_date": "2024-06-12", "new_rate": 2, "old_rate": 1}]}
    v = Alpaca("PKTESTKEY", "secret-secret", transport=ex)
    r = fetch(v, cache, "SPY", utc(2024, 6, 10), utc(2024, 6, 12), NOW)
    assert r["outside_session_dropped"] == 2 and r["added"] == 26 and r["coverage"]["missing_bars"] == 0      # two sessions of 13 bars
    ex.requests.clear()
    r = fetch(v, cache, "SPY", utc(2024, 6, 11), utc(2024, 6, 13), NOW)                    # a later start continues the stored span
    asked = next(q for m, h, p, _, q in ex.requests if p.endswith("/bars"))
    assert asked["start"] == "2024-06-11T20:00:00Z" and asked["feed"] == "sip" and r["added"] == 13 and r["duplicates"] == 0
    assert next(q for m, h, p, _, q in ex.requests if "corporate" in p)["start"] == "2024-06-10"
    assert cache.manifest("alpaca", "SPY", "30m")["requested_from"] == "2024-06-10T00:00:00Z"
    d, info = load_other(tmp_path, "SPY")
    assert info["rows"] == 39 and set(d.c) == {500.0} and not d.synthetic
    assert [(a.kind, a.ex_date, a.amount) for a in d.actions] == [("dividend", "2024-06-11", Decimal("1.75")), ("split", "2024-06-12", Decimal(2))]
    ex.requests.clear()
    fetch(v, cache, "SPY", utc(2024, 6, 7), utc(2024, 6, 13), NOW)                         # an earlier start asks for the whole span again
    assert next(q for m, h, p, _, q in ex.requests if p.endswith("/bars"))["start"] == "2024-06-07T00:00:00Z" and len(cache.load("alpaca", "SPY", "30m")) == 52


def test_oanda_history_keeps_bid_and_ask_and_other_markets_stay_unverified(tmp_path):
    clock, cache = SteppingClock(NOW), ParquetCache(tmp_path)
    r = fetch(Oanda("token-token", "101-001-1-001", transport=FakeExchange(clock, "1.08")), cache, "EUR_USD", utc(2024, 6, 10), utc(2024, 6, 12), NOW)
    df = cache.load("oanda", "EUR_USD", "30m")
    assert r["added"] == 96 == len(df) and {"bid_open", "ask_open", "bid_close", "ask_close"} <= set(df.columns)
    p = prepare(tmp_path)
    assert set(p["available"]) == {"EUR_USD"} and p["unavailable"]["SPY"]["status"] == p["unavailable"]["BTC/USDT"]["status"] == "UNVERIFIED"


def test_a_blocked_host_raises_and_stores_nothing(tmp_path):
    ex = FakeExchange(SteppingClock(NOW), "500")
    ex.down = 99
    with pytest.raises((requests.RequestException, RuntimeError)):
        fetch(Alpaca("PKTESTKEY", "secret-secret", transport=ex), ParquetCache(tmp_path), "SPY", NOW - timedelta(days=2), NOW, NOW)
    assert ParquetCache(tmp_path).load("alpaca", "SPY", "30m") is None


def test_each_market_is_studied_on_its_own(tmp_path, monkeypatch):
    """Fetching a second market may not change the frozen BTC/USDT study, and the second study has its own manifest and refusals."""
    from horizonlab import cli
    from horizonlab.research import single, study
    from horizonlab.util import digest
    clock, root, out = SteppingClock(NOW), tmp_path / "data", tmp_path / "study_eurusd"
    fetch(Oanda("token-token", "101-001-1-001", transport=FakeExchange(clock, "1.08")), ParquetCache(root), "EUR_USD", utc(2024, 6, 10), utc(2024, 6, 12), NOW)
    with single.only(root, "BTC/USDT") as view:
        assert prepare(view)["available"] == {}                                          # the currency data beside it is not picked up
    with single.only(root, "EUR_USD") as view:
        dev = {"data": prepare(view), "selection": {"grid": [1.0], "criterion": "c", "selected": {"SESSION_1": 1.0}, "purged": "p"}, "runs": []}
    assert set(dev["data"]["available"]) == {"EUR_USD"}
    out.mkdir()
    (out / "development.json").write_text(json.dumps(dev, default=str))
    man = tmp_path / "study_manifest_eurusd.json"
    m = single.freeze(out, man, "EUR_USD")
    assert m["sha256"] == digest(m["body"], 64) and m["body"]["symbols_required"] == ["EUR_USD"] and m["body"]["data"]["unavailable"] == {} and m["body"]["version"] == 1
    shipped = json.loads((ROOT / "config" / "study_manifest.json").read_text())["body"]
    assert {k for k in shipped if shipped[k] != m["body"][k]} <= {"alpha_selection", "data", "forecast", "retrieval", "revisions", "study", "symbols_required", "version"}         # the rules are the same
    fetch(Oanda("token-token", "101-001-1-001", transport=FakeExchange(clock, "1.08")), ParquetCache(root), "EUR_USD", utc(2024, 6, 10), utc(2024, 6, 13), NOW)
    with pytest.raises(SystemExit, match="differ from the frozen fingerprint"):
        single.evaluate(root, out, man, "EUR_USD")
    assert not (out / "evaluation_access_log.jsonl").exists()                            # refused before the final period was looked at
    monkeypatch.setattr(cli, "MANIFEST", tmp_path / "study_manifest.json")
    monkeypatch.setenv("HORIZONLAB_HOME", str(tmp_path))
    with pytest.raises(SystemExit, match="frozen already"):
        cli.main(["study", "freeze", "--symbol", "EUR_USD"])
    with pytest.raises(SystemExit, match="UNVERIFIED: no genuine SPY history"):
        cli.main(["study", "develop", "--symbol", "SPY"])


@pytest.mark.parametrize("k", ["", "_eurusd"])
def test_shipped_manifests_are_intact_and_belong_to_the_shipped_results(k):
    from horizonlab.research import study
    from horizonlab.util import digest
    m = json.loads((ROOT / "config" / f"study_manifest{k}.json").read_text())
    log = [json.loads(x) for x in (ROOT / "config" / f"evaluation_access_log{k}.jsonl").read_text().splitlines()]
    text = (ROOT / "docs" / f"HISTORICAL_RESULTS{k.upper()}.md").read_text()
    assert digest(m["body"], 64) == m["sha256"] == log[-1]["manifest"] and m["sha256"][:16] in text
    assert m["code_fingerprint_at_freeze"] == study.code_fingerprint() == log[-1]["code"] and m["frozen_at"] < log[-1]["at"]

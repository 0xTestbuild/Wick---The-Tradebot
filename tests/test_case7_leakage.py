"""Acceptance case 7: nothing after a cutoff can change what was decided or forecast before it. Vintages and score versions."""
import json

import numpy as np
import pytest
from helpers import D

from horizonlab.config import Category, Mode, RunConfig
from horizonlab.data.synthetic import generate
from horizonlab.db import Store
from horizonlab.forecasting import ForecastBook, Forecaster, correct_score
from horizonlab.market import CorporateAction, InstrumentData
from horizonlab.runner import make_book, replay
from horizonlab.util import epoch, iso, parse_iso, utc

HIST, START, CUT, END = utc(2022, 1, 1), utc(2024, 1, 1), utc(2024, 3, 15, 12), utc(2024, 4, 30)


def tampered(d: InstrumentData, factor=1.7) -> InstrumentData:
    f = d.frame()
    late = f["close_ts"] > epoch(CUT)
    f.loc[late, ["open", "high", "low", "close"]] *= factor
    return InstrumentData(d.symbol, f, d.actions, source=d.source)


def run(d, sym):
    cfg = RunConfig(label="t", mode=Mode.OFFLINE, symbols=(sym,), entry_gate=False)
    st = Store(":memory:", "offline")
    book = make_book("b", {sym: d}, cfg, START, END)
    book.persist(st, START, {})
    replay(st, cfg, "r", {sym: d}, book, START, END)
    return st


@pytest.mark.parametrize("sym", ["BTC/USDT", "EUR_USD", "SPY"])
def test_later_prices_cannot_change_earlier_records(sym):
    d = generate(sym, HIST, utc(2024, 5, 1), 3)
    a, b = run(d, sym), run(tampered(d), sym)
    cut = iso(CUT)
    qs = ["SELECT decision_id, symbol, category, action, reason_code, reason, detail, known_at FROM decisions WHERE known_at<=? ORDER BY decision_id",
          "SELECT forecast_id, status, predicted_return, reference_price, data_vintage, detail FROM forecasts WHERE issued_at<=? ORDER BY forecast_id",
          "SELECT score_id, status, actual_return, error FROM forecast_scores WHERE known_at<=? ORDER BY score_id",
          "SELECT event_id, event_type, payload FROM journal WHERE known_at<=? ORDER BY seq", "SELECT known_at, equity_usd, nlv_usd FROM snapshots WHERE known_at<=? ORDER BY snapshot_id",
          "SELECT review_id, outcome, reason, detail FROM extension_reviews WHERE known_at<=? ORDER BY review_id"]
    for q in qs:
        assert [tuple(r) for r in a.all(q, (cut,))] == [tuple(r) for r in b.all(q, (cut,))], q[:60]
    assert a.one("SELECT COUNT(*) FROM decisions WHERE known_at<=?", (cut,))[0] > 50
    # and the later part did change, so the test would notice a leak
    q = "SELECT predicted_return FROM forecasts WHERE issued_at>? AND model='ridge' ORDER BY forecast_id"
    assert [tuple(r) for r in a.all(q, (cut,))] != [tuple(r) for r in b.all(q, (cut,))]
    a.close(), b.close()


def test_training_rows_have_matured_before_the_fit():
    d = generate("BTC/USDT", HIST, utc(2024, 5, 1), 3)
    f = Forecaster(d, RunConfig(label="t", symbols=("BTC/USDT",)).forecast)
    for h in ("SESSION_1", "CONT_DAY_7", "CONT_MONTH_1"):
        J, _ = f.labels(h)
        i = f.n - 40
        fit = f.fit(h, i)
        if fit.ok:
            last = int(np.searchsorted(f.R, epoch(parse_iso(fit.trained_to))))
            assert J[last] <= epoch(parse_iso(fit.fit_at)) <= f.R[i]


def test_dividends_and_splits_enter_the_signal_series_only_on_their_date():
    d = generate("SPY", HIST, utc(2024, 5, 1), 3)
    late = InstrumentData("SPY", d.frame(), (*d.actions, CorporateAction("split", "2024-04-02", D(2))), source="t")
    k = int(np.searchsorted(d.cl, epoch(CUT)))
    assert np.array_equal(d.sig_factor[:k], late.sig_factor[:k]) and late.sig_factor[-1] == pytest.approx(2 * d.sig_factor[-1])


@pytest.fixture(scope="module")
def book():
    d = generate("BTC/USDT", HIST, utc(2024, 5, 1), 3)
    f = d.frame()
    gap = (f["close_ts"] > epoch(utc(2024, 2, 10, 20))) & (f["close_ts"] <= epoch(utc(2024, 2, 11, 1)))
    d = InstrumentData("BTC/USDT", f[~gap], source="t")                # one missing evening
    cfg = RunConfig(label="t", symbols=("BTC/USDT",))
    st = Store(":memory:", "offline")
    b = ForecastBook("b", {"BTC/USDT": d}, cfg.forecast).build(START, utc(2024, 3, 1))
    b.persist(st, START, {})
    yield st, b
    st.close()


def test_every_opportunity_is_accounted_for(book):
    st, b = book
    q = lambda s: st.one(s)[0]                                                          # noqa: E731
    total = q("SELECT COUNT(*) FROM forecasts WHERE horizon='SESSION_1' AND model='ridge'")
    abst = q("SELECT COUNT(*) FROM forecasts WHERE horizon='SESSION_1' AND model='ridge' AND status='ABSTAINED'")
    scored = q("SELECT COUNT(*) FROM forecast_scores s JOIN forecasts f USING(forecast_id) WHERE horizon='SESSION_1' AND model='ridge' AND s.status='SCORED'")
    missing = q("SELECT COUNT(*) FROM forecast_scores s JOIN forecasts f USING(forecast_id) WHERE horizon='SESSION_1' AND model='ridge' AND s.status='MISSING'")
    pend = q("SELECT COUNT(*) FROM forecasts f LEFT JOIN forecast_scores s USING(forecast_id) WHERE horizon='SESSION_1' AND model='ridge' AND f.status='ISSUED' AND s.score_id IS NULL")
    assert total == 60 == abst + scored + missing + pend and (abst, missing, pend) == (1, 1, 1)
    assert "missing or stale" in json.loads(st.one("SELECT detail FROM forecasts WHERE status='ABSTAINED' AND horizon='SESSION_1'")[0])["abstain_reason"]
    assert q("SELECT COUNT(*) FROM forecast_scores s JOIN forecasts f USING(forecast_id) WHERE horizon='YEAR_1'") == 0


def test_a_data_correction_adds_a_version_and_keeps_the_first(book):
    st, _ = book
    r = st.one("SELECT s.* FROM forecast_scores s JOIN forecasts f USING(forecast_id) WHERE f.horizon='SESSION_1' AND f.model='ridge' ORDER BY s.known_at LIMIT 1")
    p = D(r["observed_price"]) * D("1.01")
    sid = correct_score(st, r["forecast_id"], p, "vendor-correction-1", utc(2024, 4, 1), "provider corrected the bar")
    rows = st.all("SELECT * FROM forecast_scores WHERE forecast_id=? ORDER BY version", (r["forecast_id"],))
    assert [x["version"] for x in rows] == [1, 2] and rows[1]["score_id"] == sid and rows[0]["error"] == r["error"] != rows[1]["error"]
    assert rows[1]["data_vintage"] == "vendor-correction-1" and rows[1]["known_at"] == "2024-04-01T00:00:00Z"
    f = st.one("SELECT * FROM forecasts WHERE forecast_id=?", (r["forecast_id"],))
    assert f["data_vintage"] != "vendor-correction-1"                      # the forecast itself is never rewritten


def test_forecasts_do_not_depend_on_positions():
    d = generate("BTC/USDT", HIST, utc(2024, 5, 1), 3)
    got = []
    for cats in ((), (Category.SHORT, Category.MID)):
        cfg = RunConfig(label="t", mode=Mode.OFFLINE, symbols=("BTC/USDT",), entry_gate=False, categories=cats)
        st = Store(":memory:", "offline")
        bk = make_book("b", {"BTC/USDT": d}, cfg, START, END)
        bk.persist(st, START, {})
        replay(st, cfg, "r", {"BTC/USDT": d}, bk, START, END)
        got.append([tuple(r) for r in st.all("SELECT forecast_id, predicted_return, status FROM forecasts WHERE book_id='b' ORDER BY 1")])
        st.close()
    assert got[0] == got[1]

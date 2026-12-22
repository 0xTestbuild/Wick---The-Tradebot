"""Acceptance case 4: original categories, venue calendars, plan dates, extension windows and late fills."""
from datetime import date, datetime, timedelta

import pytest
from helpers import D, broker_factory, doc, fc, flat_bars, run_spec, spec

from horizonlab.calendars import get_calendar
from horizonlab.config import DEFAULT_HORIZONS, INTRADAY_SHORT, Category
from horizonlab.horizons import PlanError, classify, extension_window, plan_dates
from horizonlab.util import UTC, add_months, parse_iso, utc

S, M, L = Category.SHORT, Category.MID, Category.LONG
NY, CR, FX = "XNYS", "CRYPTO", "FX"


def plan(cal, day, cat, cfg=None):
    c = get_calendar(cal)
    return plan_dates(c, cat, cfg or DEFAULT_HORIZONS[cat], c.session_for_label(date.fromisoformat(day)))


def test_month_arithmetic_clips_to_the_last_day():
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert add_months(date(2024, 12, 15), 1) == date(2025, 1, 15)


@pytest.mark.parametrize("a,b,cat", [("2024-03-01", "2024-03-01", S), ("2024-03-01", "2024-03-08", S), ("2024-03-01", "2024-03-09", M),
                                     ("2024-03-01", "2024-06-01", M), ("2024-03-01", "2024-06-02", L), ("2023-11-30", "2024-02-29", M), ("2024-02-29", "2025-02-28", L)])
def test_category_boundaries(a, b, cat):
    assert classify(date.fromisoformat(a), date.fromisoformat(b)) == cat


@pytest.mark.parametrize("cal,day,cat,nominal,review", [
    (NY, "2024-03-01", S, "2024-03-04", "2024-03-04T20:30:00Z"),       # Friday to Monday
    (NY, "2024-03-28", S, "2024-04-01", "2024-04-01T19:30:00Z"),       # Good Friday and the change to summer time
    (NY, "2024-11-27", S, "2024-11-29", "2024-11-29T17:30:00Z"),       # Thanksgiving, then an early close
    (CR, "2024-03-01", S, "2024-03-02", "2024-03-02T23:30:00Z"),       # crypto trades on Saturday
    (FX, "2024-03-01", S, "2024-03-04", "2024-03-04T21:30:00Z"),       # FX weekend
    (FX, "2024-12-24", S, "2024-12-26", "2024-12-26T21:30:00Z"),       # FX closed on 25 December
    (NY, "2024-01-31", M, "2024-02-29", "2024-02-29T20:30:00Z"),       # month end clips to the leap day
    (NY, "2024-05-31", M, "2024-06-30", "2024-07-01T19:30:00Z"),       # target falls on a Sunday: next session
    (CR, "2024-02-29", L, "2025-02-28", "2025-02-28T23:30:00Z"),       # leap day plus one year
    (NY, "2024-01-02", L, "2025-01-02", "2025-01-02T20:30:00Z"),
])
def test_plan_dates(cal, day, cat, nominal, review):
    p = plan(cal, day, cat)
    assert p.nominal_target == date.fromisoformat(nominal) and p.target_review == parse_iso(review)
    assert p.target_review < p.execution_window_end <= p.hard_limit


@pytest.mark.parametrize("cal", [NY, CR, FX])
@pytest.mark.parametrize("cat", [S, M, L])
def test_every_session_of_three_years_gives_a_valid_plan(cal, cat):
    c, h = get_calendar(cal), DEFAULT_HORIZONS[cat]
    for s in c.sessions:
        if not date(2023, 1, 1) <= s.label <= date(2025, 12, 31):
            continue
        p = plan_dates(c, cat, h, s)
        assert classify(p.anchor_session, p.nominal_target) == cat
        w = extension_window(c, h, p)
        cap = s.label + timedelta(days=7) if cat == S else add_months(s.label, 3 if cat == M else 13)
        assert c.last_session_opened(p.hard_limit - timedelta(seconds=1)).label <= cap
        if w.reason is None:
            assert p.target_review < w.review and w.window_end <= p.hard_limit
            assert (w.nominal - p.nominal_target).days <= {S: 5, M: 7, L: 31}[cat]


def test_long_hard_limit_is_thirteen_months():
    p = plan(NY, "2024-01-02", L)
    assert p.hard_limit == parse_iso("2025-01-31T21:00:00Z")       # 2 February 2025 is a Sunday, so the limit rolls back
    w = extension_window(get_calendar(NY), DEFAULT_HORIZONS[L], p)
    assert w.review == parse_iso("2025-01-31T20:30:00Z")


def test_config_that_leaves_its_category_is_rejected():
    with pytest.raises(PlanError):
        plan(NY, "2024-03-01", S, DEFAULT_HORIZONS[S].model_copy(update={"target_unit": "day", "target_n": 9}))


def test_intraday_preset_is_flat_the_same_day():
    p = plan(NY, "2024-11-29", S, INTRADAY_SHORT)
    assert p.mandatory_flat == parse_iso("2024-11-29T17:30:00Z") and p.hard_limit == parse_iso("2024-11-29T18:00:00Z")
    assert extension_window(get_calendar(NY), INTRADAY_SHORT, p).reason == "MANDATORY_FLAT"


def test_review_is_the_last_bar_ending_thirty_minutes_before_the_close():
    c = get_calendar(NY)
    assert c.review_time(c.session_for_label(date(2024, 7, 3))) == utc(2024, 7, 3, 16, 30)       # 13:00 New York close
    assert c.session_for_label(date(2024, 7, 4)) is None and not c.is_open(datetime(2024, 7, 6, 15, tzinfo=UTC))
    assert c.next_review(utc(2024, 2, 1, 21), "month") == utc(2024, 3, 1, 20, 30)
    assert c.next_review(utc(2024, 2, 1, 21), "year") == utc(2025, 1, 2, 20, 30)


def test_a_yearly_position_closed_on_day_two_stays_yearly():
    bars = flat_bars("SPY", "2024-01-02T19:30:00Z", "2024-01-04T21:00:00Z", 100, {"2024-01-03T15:00:00Z": 70})
    st, eng = run_spec(spec("SPY", bars, [dict(at="2024-01-02T20:30:00Z", category="LONG", qty="0.05", stop_distance="20")], start="2024-01-02T19:30:00Z", end="2024-01-04T21:00:00Z",
                            forecasts=[fc("SPY", "YEAR_1", "2024-01-02T20:30:00Z", "2025-01-02T20:30:00Z")]))
    t = next(iter(eng.trades.values()))
    assert t.status == "CLOSED" and t.category == "LONG" and (t.closed_at - t.opened_at).days == 0
    assert t.exit_reason == "PROTECTIVE_STOP" and classify(t.opened_at.date(), t.closed_at.date()) == S
    # its one year forecast is still pending, unaffected by the sale
    assert st.one("SELECT COUNT(*) FROM forecast_scores")[0] == 0
    st.close()


def test_a_late_venue_fill_is_overdue_and_not_an_extension():
    """The market is halted at the exit. The position stays open past its window, is marked overdue and later fills."""
    bars = [b for b in flat_bars("SPY", "2024-03-05T19:30:00Z", "2024-03-07T21:00:00Z", 100) if not "2024-03-06T20:30:00Z" <= b[0] < "2024-03-07T16:00:00Z"]
    st, eng = run_spec(spec("SPY", bars, [dict(at="2024-03-05T20:30:00Z", category="SHORT", qty="0.05", stop_distance="20")], start="2024-03-05T19:30:00Z", end="2024-03-07T21:00:00Z",
                            forecasts=[fc("SPY", "SESSION_1", "2024-03-05T20:30:00Z", "2024-03-06T20:30:00Z")]))
    t = next(iter(eng.trades.values()))
    ev = [r["event"] for r in st.all("SELECT event FROM trade_events ORDER BY seq")]
    assert t.extensions == 0 and "DEADLINE_EXTENDED" not in ev and "OVERDUE" in ev and t.status == "CLOSED"
    assert t.closed_at > t.execution_window_end and t.active_deadline == t.original_deadline
    closed = doc(st.one("SELECT payload FROM trade_events WHERE event='CLOSED'"), "payload")
    assert closed["late"] is True
    inc = [(r["kind"], r["status"]) for r in st.all("SELECT * FROM incidents WHERE kind='EXIT_OVERDUE' ORDER BY seq")]
    assert inc == [("EXIT_OVERDUE", "OPEN"), ("EXIT_OVERDUE", "RESOLVED")]
    st.close()


def test_monthly_scan_happens_once_on_the_first_session_of_the_month():
    from horizonlab.config import Mode, RunConfig
    from horizonlab.data.synthetic import generate
    from horizonlab.db import Store
    from horizonlab.runner import make_book, replay
    a, b = utc(2024, 1, 1), utc(2024, 4, 30)
    d = {"SPY": generate("SPY", utc(2023, 1, 1), utc(2024, 5, 1), 1)}
    cfg = RunConfig(label="t", mode=Mode.OFFLINE, symbols=("SPY",), categories=(M, L))
    st = Store(":memory:", "offline")
    replay(st, cfg, "r", d, make_book("b", d, cfg, a, b), a, b)
    days = {c: [r[0] for r in st.all("SELECT DISTINCT scheduled_for FROM decisions WHERE category=? AND action IN ('SKIP','ENTER') AND reason_code<>'ENTRY_NOT_FILLED' ORDER BY 1", (c,))] for c in ("MID", "LONG")}
    assert days["MID"] == days["LONG"] == ["2024-01-02T20:30:00Z", "2024-02-01T20:30:00Z", "2024-03-01T20:30:00Z", "2024-04-01T19:30:00Z"]
    st.close()


_ = (D, broker_factory)

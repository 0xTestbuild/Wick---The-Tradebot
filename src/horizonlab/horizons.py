"""Original holding categories, plan dates and extension windows.

A category describes the intended holding period fixed before entry. It is never recomputed from actual age.
Nominal targets, executable windows and hard limits are separate fields.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from .calendars import BAR, Session, VenueCalendar
from .config import Category, HorizonConfig
from .util import add_months

EXEC_WINDOW = BAR              # an exit decided at a review executes in the following 30 minute bar
SHORT_CAP = timedelta(days=7)
MID_CAP_MONTHS = 3


def classify(start: date, end: date) -> Category:
    """Classify an intended holding period by calendar dates."""
    if end <= start:
        return Category.SHORT
    if end <= start + SHORT_CAP:
        return Category.SHORT
    if end <= add_months(start, MID_CAP_MONTHS):
        return Category.MID
    return Category.LONG


def category_cap(category: Category, anchor: date, cfg: HorizonConfig) -> date:
    """Last calendar date on which a position of this category may still be open."""
    if category == Category.SHORT:
        return anchor + SHORT_CAP
    if category == Category.MID:
        return add_months(anchor, MID_CAP_MONTHS)
    return add_months(anchor, cfg.target_n + (cfg.extension_n if cfg.extension_unit == "month" else 0))


@dataclass(frozen=True)
class PlanDates:
    category: Category
    anchor_session: date
    nominal_target: date            # pure calendar arithmetic, may fall on a closed day
    target_review: datetime         # published review at which the exit or extension decision is taken
    execution_window_end: datetime  # the exit should fill before this
    hard_limit: datetime            # never planned past this, extension or not
    hard_reason: str
    mandatory_flat: datetime | None = None


class PlanError(ValueError):
    pass


def entry_session(cal: VenueCalendar, decision_time: datetime, fill_time: datetime, window_bars: int) -> Session:
    """Session that owns an entry. A fill that slips over the session boundary inside its published entry
    window still belongs to the review session that authorised it."""
    s = cal.last_session_opened(decision_time - timedelta(seconds=1))
    if fill_time <= decision_time + (window_bars + 1) * BAR or cal.session_at(fill_time) is None:
        return s
    return cal.session_at(fill_time) or s


def _latest_window_end(cal: VenueCalendar, d: date) -> datetime:
    return cal.on_or_before(d).close


def plan_dates(cal: VenueCalendar, category: Category, cfg: HorizonConfig, s0: Session) -> PlanDates:
    a = s0.label
    flat = None
    if cfg.intraday:
        flat = cal.review_time(s0)
        return PlanDates(category, a, a, flat, flat + EXEC_WINDOW, flat + EXEC_WINDOW,
                         "intraday preset: mandatory flat time", flat)
    if cfg.target_unit == "session":
        tgt = cal.offset(s0, cfg.target_n)
        nominal = tgt.label
    else:
        nominal = add_months(a, cfg.target_n) if cfg.target_unit == "month" else a + timedelta(days=cfg.target_n)
        tgt = cal.on_or_after(nominal)
    cap = category_cap(category, a, cfg)
    if tgt.label > cap:                       # rolling forward would leave the category: roll back instead
        tgt = cal.on_or_before(min(nominal, cap))
        if tgt.index <= s0.index:
            raise PlanError("no eligible review inside the category limit")
    if classify(a, nominal) != category:
        raise PlanError(f"configured target {nominal} is not a {category} holding period")
    if cfg.extension_unit == "session":
        ext_nominal = cal.offset(tgt, cfg.extension_n).label
    elif cfg.extension_unit == "day":
        ext_nominal = nominal + timedelta(days=cfg.extension_n)
    else:
        ext_nominal = add_months(a, cfg.target_n + cfg.extension_n)
    hard_date = max(min(ext_nominal, cap), tgt.label)
    hard = _latest_window_end(cal, hard_date)
    why = "category limit" if cap <= ext_nominal else "default extension limit"
    rv = cal.review_time(tgt)
    return PlanDates(category, a, nominal, rv, rv + EXEC_WINDOW, hard, why, flat)


@dataclass(frozen=True)
class ExtensionWindow:
    nominal: date | None
    review: datetime | None
    window_end: datetime | None
    reason: str | None = None       # set when no extension window exists


def extension_window(cal: VenueCalendar, cfg: HorizonConfig, plan: PlanDates) -> ExtensionWindow:
    """The single permitted revised deadline. Rolls back, never forward, so the window meets the hard limit."""
    if plan.mandatory_flat is not None:
        return ExtensionWindow(None, None, None, "MANDATORY_FLAT")
    if cfg.extension_n <= 0:
        return ExtensionWindow(None, None, None, "EXTENSIONS_DISABLED")
    cur = cal.last_session_opened(plan.target_review)
    if cfg.extension_unit == "session":
        nxt = cal.offset(cur, cfg.extension_n)
        nominal = nxt.label
    else:
        if cfg.extension_unit == "day":
            nominal = plan.nominal_target + timedelta(days=cfg.extension_n)
        else:
            nominal = add_months(plan.anchor_session, cfg.target_n + cfg.extension_n)
        nxt = cal.on_or_before(nominal)
    if nxt.index <= cur.index:
        return ExtensionWindow(nominal, None, None, "HARD_LIMIT")
    rv = cal.review_time(nxt)
    if rv + EXEC_WINDOW > plan.hard_limit:
        return ExtensionWindow(nominal, rv, rv + EXEC_WINDOW, "HARD_LIMIT")
    return ExtensionWindow(nominal, rv, rv + EXEC_WINDOW)


def with_deadline(plan: PlanDates, w: ExtensionWindow) -> PlanDates:
    assert w.review and w.window_end
    return replace(plan, target_review=w.review, execution_window_end=w.window_end)

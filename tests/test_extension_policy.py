"""The policy function on its own: every guardrail, the order of tests, the hurdle boundary and the quantile rule."""
from datetime import timedelta
from decimal import Decimal

import pytest
from helpers import D

from horizonlab.config import ExtensionConfig
from horizonlab.extension import GUARD_TEXT, ExtensionInput, evaluate
from horizonlab.forecasting import ErrorHistory, Forecast, quantile_nearest_rank
from horizonlab.util import utc

T = utc(2024, 3, 6, 20, 30)


def make(pred="0.01", err="0.002", n=30, ref="90", now="90.2", qty="0.1", fee="0.02", direction=1, **kw) -> ExtensionInput:
    q, entry, f = D(qty), D("90"), D(fee)
    guards = {k: True for k in GUARD_TEXT} | kw.pop("guards", {})
    cont = Forecast("c", "SPY", "CONT_SESSION_1", "ridge", "ISSUED", T, T + timedelta(days=1), D(now), D(pred), "v") if pred is not None else None
    life = lambda p: direction * (p - entry) * q - 2 * f        # noqa: E731
    base = dict(as_of=T, direction=direction, notional_usd=q * D(now), reference_original=D(ref), mid=D(now), executable_now=D(now), lifetime_at=life,
                receipt_at=lambda p: p * q - f, exit_fee_usd=f, break_even_price=D("90.4"), continuation=cont, errors=ErrorHistory([D(err)] * n, "test", n),
                original_forecast=None, guards=guards, original_deadline=T, revised_deadline=T + timedelta(days=1), gross_result_usd=direction * (D(now) - entry) * q)
    return ExtensionInput(**(base | kw))


def test_approved_when_every_test_passes():
    r = evaluate(make(), ExtensionConfig())
    assert r.extend and r.outcome == "approved" and r.reason_code == "APPROVED"


@pytest.mark.parametrize("guard", list(GUARD_TEXT))
def test_each_guardrail_blocks_even_with_a_huge_forecast(guard):
    r = evaluate(make(pred="0.5", guards={guard: False}), ExtensionConfig())
    assert not r.extend and r.outcome == "blocked" and r.reason_code == guard


def test_guardrails_also_bind_the_research_policy():
    r = evaluate(make(guards={"HARD_LIMIT": False}), ExtensionConfig(policy="always"))
    assert not r.extend and r.reason_code == "HARD_LIMIT"


def test_a_price_loss_is_not_a_fee_loss_and_wrong_direction_is_ineligible():
    r = evaluate(make(now="89.9"), ExtensionConfig())
    assert r.outcome == "ineligible" and r.reason_code == "MOVE_NOT_FAVORABLE"
    assert r.detail["loss_kind"] == "entry and exit prices produced a loss"


def test_favorable_from_reference_but_worse_than_entry_is_a_price_loss():
    r = evaluate(make(ref="89", now="89.9", pred="0.03"), ExtensionConfig())
    assert r.eligible and r.detail["loss_kind"] == "entry and exit prices produced a loss"


def test_profitable_trade_ends_on_schedule_except_in_the_forward_test():
    assert evaluate(make(now="91"), ExtensionConfig()).reason_code == "ALREADY_PROFITABLE"
    r = evaluate(make(now="91"), ExtensionConfig(policy="dynamic_any_pnl"))
    assert r.eligible and r.outcome in ("approved", "denied")


def test_lifetime_result_must_become_positive():
    r = evaluate(make(pred="0.002", err="0"), ExtensionConfig())
    assert r.reason_code == "LIFETIME_NOT_POSITIVE"


def test_benefit_equal_to_the_hurdle_is_not_enough():
    # price must rise by 0.40 to break even; choose a gain whose conservative value equals one cent exactly
    pred = (D("0.05") / D("0.1")) / D("90.2")
    r = evaluate(make(pred=pred, err=str(Decimal("0.04") / D("9.02"))), ExtensionConfig())
    assert D(r.detail["incremental_usd"]) == D("0.05") and D(r.detail["conservative_usd"]) == D("0.01") == D(r.detail["hurdle_usd"])
    assert r.reason_code == "BELOW_HURDLE"


def test_hurdle_scales_with_notional():
    r = evaluate(make(qty="10", fee="0.02"), ExtensionConfig())
    assert D(r.detail["hurdle_usd"]) == D("0.902")


def test_negative_overestimation_errors_never_add_benefit():
    r = evaluate(make(err="-0.05"), ExtensionConfig())
    assert D(r.detail["uncertainty_usd"]) == 0 and D(r.detail["conservative_usd"]) == D(r.detail["incremental_usd"])


def test_expected_financing_reduces_the_value_of_holding():
    a = D(evaluate(make(), ExtensionConfig()).detail["incremental_usd"])
    b = D(evaluate(make(expected_financing_usd=D("-0.03")), ExtensionConfig()).detail["incremental_usd"])
    assert a - b == D("0.03")


def test_no_forecast_and_short_history():
    assert evaluate(make(pred=None), ExtensionConfig()).reason_code == "NO_CONTINUATION_FORECAST"
    assert evaluate(make(n=29), ExtensionConfig()).reason_code == "INADEQUATE_HISTORY"


def test_fixed_policy_still_records_what_the_dynamic_policy_would_do():
    r = evaluate(make(), ExtensionConfig(policy="fixed"))
    assert not r.extend and r.reason_code == "FIXED_DEADLINE_POLICY" and r.detail["dynamic_policy_decision"] == "APPROVED"


def test_nearest_rank_quantile():
    v = [D(i) for i in range(1, 31)]
    assert quantile_nearest_rank(v, D("0.90")) == 27           # ceil(0.9 * 30) = 27th smallest
    assert quantile_nearest_rank(v[:1], D("0.90")) == 1
    assert quantile_nearest_rank([D(5), D(1), D(3)], D("0.90")) == 5


def test_short_position_is_symmetric():
    r = evaluate(make(direction=-1, now="89.8", pred="-0.01"), ExtensionConfig())
    assert r.extend and D(r.detail["exit_now"]["lifetime_usd"]) == D("-0.02")

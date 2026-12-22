"""Automatic extension policy. A pure function of one decision snapshot, shared by every mode.

Order of checks: guardrails, then eligibility, then evidence, then the two economic tests. The first failure decides.
Both actions are valued at the same comparison time. Entry fees and existing losses appear in both lifetime results and
cancel in the incremental comparison. The bid or ask already contains the spread, so it is never charged again.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from .config import ExtensionConfig
from .forecasting import ErrorHistory, Forecast, quantile_nearest_rank
from .util import D0, ds, iso, money

GUARD_TEXT = {
    "RISK_EXIT": "A protective or risk exit is already in progress.",
    "ENTRY_HALT": "A risk halt is active for this allocation.",
    "MARKET_CLOSED": "The market is closed or halted.",
    "MANDATORY_FLAT": "The plan must be flat before the session ends.",
    "PRIOR_EXTENSION": "The plan was already extended once.",
    "HARD_LIMIT": "The revised deadline would miss the hard limit.",
    "REVIEW_LATE": "The review ran after its execution window, for example after a restart, so the plan ends now.",
    "THESIS_BROKEN": "The original trade reason no longer holds.",
    "STALE_QUOTE": "The latest usable quote is too old.",
    "EXTENSIONS_DISABLED": "Extensions are disabled for this plan.",
}


@dataclass
class ExtensionInput:
    as_of: datetime
    direction: int
    notional_usd: Decimal
    reference_original: Decimal          # forecast reference, split adjusted to today's shares
    mid: Decimal
    executable_now: Decimal              # liquidation side price including assumed slippage
    lifetime_at: Callable[[Decimal], Decimal]     # lifetime USD result if liquidated at an executable price
    receipt_at: Callable[[Decimal], Decimal]      # USD received (or margin P&L) at that price after exit costs
    exit_fee_usd: Decimal
    break_even_price: Decimal | None
    continuation: Forecast | None
    errors: ErrorHistory | None
    original_forecast: Forecast | None
    guards: dict[str, bool]              # code -> passed
    original_deadline: datetime
    revised_deadline: datetime | None
    expected_financing_usd: Decimal = D0
    opportunity_cost_usd: Decimal = D0
    opportunity_note: str = "No competing trade is charged here. The paired full portfolio replay measures it."
    gross_result_usd: Decimal = D0       # result from prices alone, before fees


@dataclass
class ExtensionResult:
    outcome: str                         # approved, denied, blocked, ineligible
    extend: bool
    eligible: bool
    reason_code: str
    reason: str
    detail: dict[str, Any] = field(default_factory=dict)


def evaluate(x: ExtensionInput, cfg: ExtensionConfig) -> ExtensionResult:
    now_life = money(x.lifetime_at(x.executable_now))
    move = (x.mid / x.reference_original - 1) * x.direction
    favorable = move > 0
    net_loss = now_life < 0
    days = Decimal((x.revised_deadline - x.as_of).total_seconds()) / 86400 if x.revised_deadline else D0
    d: dict[str, Any] = {
        "policy": cfg.policy, "policy_version": cfg.version, "as_of": iso(x.as_of), "original_deadline": iso(x.original_deadline),
        "revised_deadline": iso(x.revised_deadline) if x.revised_deadline else None, "extra_days": round(float(days), 3),
        "direction": x.direction, "reference_original": ds(x.reference_original), "mid_now": ds(x.mid),
        "executable_now": ds(x.executable_now), "observed_move": ds(move.quantize(Decimal("0.00000001"))),
        "direction_favorable_so_far": favorable, "original_forecast_id": x.original_forecast.forecast_id if x.original_forecast else None,
        "exit_now": {"lifetime_usd": ds(now_life), "receipt_usd": ds(money(x.receipt_at(x.executable_now))), "exit_fee_usd": ds(money(x.exit_fee_usd))},
        "break_even_price": ds(x.break_even_price), "gross_result_usd": ds(money(x.gross_result_usd)),
        "loss_kind": ("fees erased a positive trade" if net_loss and x.gross_result_usd > 0 else
                      "entry and exit prices produced a loss" if net_loss else "no loss"),
        "notional_usd": ds(money(x.notional_usd)), "guards": {k: ("pass" if v else "fail") for k, v in x.guards.items()},
        "opportunity_cost_usd": ds(x.opportunity_cost_usd), "opportunity_note": x.opportunity_note,
        "cash_return_assumption": f"released cash earns {cfg.cash_return_annual} per year",
        "assumptions": "Same spread, slippage and fee schedule for both actions. Position size unchanged, no added capital.",
        "additional_capital_usd": "0"}

    # value of holding, computed whenever a continuation estimate exists so that denials also show the numbers
    econ_ok: tuple[bool, str, str] | None = None
    hurdle = max(cfg.hurdle_abs, cfg.hurdle_pct * x.notional_usd)
    d["hurdle_usd"] = ds(money(hurdle))
    c, e = x.continuation, x.errors
    evidence: tuple[str, str] | None = None
    if c is None or c.predicted is None:
        why = c.detail.get("abstain_reason", "") if c else "none was issued"
        evidence = ("NO_CONTINUATION_FORECAST", f"No usable forecast exists for the extra interval ({why}).")
    if e is not None:
        d["errors"] = {"count": e.n, "required": cfg.min_errors, "grouping": e.grouping, "matured_including_overlapping": e.total_matured,
                       "quantile": str(cfg.quantile), "method": "nearest rank"}
    if evidence is None and (e is None or e.n < cfg.min_errors):
        evidence = ("INADEQUATE_HISTORY", f"Only {e.n if e else 0} comparable past intervals exist; {cfg.min_errors} are required.")
    if c is not None and c.predicted is not None:
        future = x.executable_now * (1 + c.predicted)
        hold_life = money(x.lifetime_at(future) + x.expected_financing_usd)
        cash_ret = money(x.receipt_at(x.executable_now) * cfg.cash_return_annual * days / 365) if cfg.cash_return_annual else D0
        incremental = hold_life - now_life - cash_ret
        d["hold"] = {"forecast_id": c.forecast_id, "predicted_return": ds(c.predicted), "expected_executable": ds(future.quantize(Decimal("0.00000001"))),
                     "lifetime_usd": ds(hold_life), "expected_financing_usd": ds(money(x.expected_financing_usd))}
        d["exit_now"]["cash_return_usd"] = ds(cash_ret)
        d["incremental_usd"] = ds(incremental)
        if e is not None and e.n:
            u = max(D0, quantile_nearest_rank(e.errors, cfg.quantile))
            deduction = money(u * x.notional_usd)
            conservative = incremental - deduction - x.opportunity_cost_usd
            d |= {"uncertainty_rate": ds(u.quantize(Decimal("0.0000000001"))), "uncertainty_usd": ds(deduction), "conservative_usd": ds(conservative),
                  "hold_conservative_lifetime_usd": ds(hold_life - deduction)}
            need_life = cfg.policy != "dynamic_any_pnl"
            if need_life and hold_life <= 0:
                econ_ok = (False, "LIFETIME_NOT_POSITIVE", "Even the expected later sale would not make the whole trade profitable.")
            elif conservative <= hurdle:
                econ_ok = (False, "BELOW_HURDLE", "After the uncertainty deduction, waiting is not worth more than the required minimum.")
            else:
                econ_ok = (True, "APPROVED", "The estimated benefit of waiting clears the uncertainty deduction and the minimum hurdle.")

    # --- decide ---
    failed = next((g for g, ok in x.guards.items() if not ok), None)
    eligible = favorable and (net_loss or cfg.policy == "dynamic_any_pnl")
    d["is_net_loss_now"] = net_loss
    if failed is not None:
        return ExtensionResult("blocked", False, eligible, failed, GUARD_TEXT[failed], d)
    if not eligible:
        code, why = ("MOVE_NOT_FAVORABLE", "The price has not moved in the predicted direction.") if not favorable else \
            ("ALREADY_PROFITABLE", "Selling now already makes money after costs, so the plan simply ends.")
        return ExtensionResult("ineligible", False, False, code, why, d)
    dynamic_code = evidence or (econ_ok[1], econ_ok[2]) if evidence or econ_ok else ("NO_ESTIMATE", "No estimate available.")
    d["dynamic_policy_decision"] = dynamic_code[0]
    if cfg.policy == "fixed":
        return ExtensionResult("denied", False, True, "FIXED_DEADLINE_POLICY", "This run always exits at the original deadline.", d)
    if cfg.policy == "always":
        return ExtensionResult("approved", True, True, "ALWAYS_EXTEND_RESEARCH",
                               "Research variant: every eligible losing trade is extended without an economic test.", d)
    if evidence is not None:
        return ExtensionResult("denied", False, True, *evidence, d)
    assert econ_ok is not None
    return ExtensionResult("approved" if econ_ok[0] else "denied", econ_ok[0], True, econ_ok[1], econ_ok[2], d)

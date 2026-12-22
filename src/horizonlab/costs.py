"""Venue rules (versioned assumptions), fees, executable prices and exit estimates.

A bid or ask already contains the spread, and an estimated fill price already contains slippage. Both amounts are
reported as "embedded in price" and are never subtracted from a result a second time.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from .config import INSTRUMENTS, CostConfig
from .models import Quote, VenueRules
from .util import CENT, D, D0, ceil_step, floor_step

RULES_EFFECTIVE = "2016-01-01"

# Offline venue metadata. Adapters replace these with values queried from the account. verified=False means the
# number was recorded without access to the venue in this environment. See docs/ASSUMPTIONS.md.
_OFFLINE: dict[str, dict] = {
    "SPY": dict(price_tick="0.01", qty_step="0.000001", min_qty="0.000001", min_notional="1", accounting="spot",
                settlement_days=1, fee_schedule="us_equity_regulatory", half_spread_bps="0.5", slippage_bps="1",
                notes="Commission free. Regulatory sell fees are totalled and rounded up to the next cent."),
    "BTC/USDT": dict(price_tick="0.01", qty_step="0.00001", min_qty="0.00001", min_notional="5", accounting="spot",
                     fee_rate="0.001", fee_asset="received", half_spread_bps="0.5", slippage_bps="2"),
    "ETH/USDT": dict(price_tick="0.01", qty_step="0.0001", min_qty="0.0001", min_notional="5", accounting="spot",
                     fee_rate="0.001", fee_asset="received", half_spread_bps="0.5", slippage_bps="2"),
    "SOL/USDT": dict(price_tick="0.01", qty_step="0.001", min_qty="0.001", min_notional="5", accounting="spot",
                     fee_rate="0.001", fee_asset="received", half_spread_bps="1", slippage_bps="3"),
    "EUR_USD": dict(price_tick="0.00001", qty_step="1", min_qty="1", min_notional="0", accounting="margin",
                    margin_rate="0.02", half_spread_bps="0.7", slippage_bps="0.3", financing_long="-0.030",
                    financing_short="0.005", accounting_quantum="0.0001"),
    "USD_JPY": dict(price_tick="0.001", qty_step="1", min_qty="1", min_notional="0", accounting="margin",
                    margin_rate="0.02", half_spread_bps="0.6", slippage_bps="0.3", financing_long="0.020",
                    financing_short="-0.055", accounting_quantum="0.0001"),
    "GBP_USD": dict(price_tick="0.00001", qty_step="1", min_qty="1", min_notional="0", accounting="margin",
                    margin_rate="0.05", half_spread_bps="0.8", slippage_bps="0.3", financing_long="-0.012",
                    financing_short="-0.012", accounting_quantum="0.0001"),
}

# Regulatory sell fees passed on by the equity broker: effective date, SEC rate per dollar sold, FINRA TAF per share.
# Recorded from memory of public notices, not verified in this environment. At $10 the one cent rounding dominates.
US_EQUITY_FEES = [("2015-01-01", "0.0000218", "0.000119"), ("2018-05-22", "0.000013", "0.000119"),
                  ("2019-04-16", "0.0000207", "0.000119"), ("2021-02-25", "0.0000051", "0.000119"),
                  ("2022-05-14", "0.0000229", "0.00013"), ("2023-02-27", "0.000008", "0.000145"),
                  ("2024-05-22", "0.0000278", "0.000166"), ("2025-05-14", "0", "0.000166")]


def offline_rules(symbol: str, costs: CostConfig | None = None) -> VenueRules:
    raw = _OFFLINE[symbol]
    kw = {k: (Decimal(v) if isinstance(v, str) and k not in ("accounting", "fee_schedule", "fee_asset", "notes") else v)
          for k, v in raw.items()}
    r = VenueRules(symbol=symbol, venue=INSTRUMENTS[symbol].venue, effective_from=RULES_EFFECTIVE,
                   source="offline metadata table (docs/ASSUMPTIONS.md)", verified=False, **kw)
    return apply_cost_config(r, costs) if costs else r


def apply_cost_config(r: VenueRules, c: CostConfig) -> VenueRules:
    fa = c.crypto_fee_asset if (c.crypto_fee_asset and r.venue == "binance") else r.fee_asset
    return replace(r, half_spread_bps=r.half_spread_bps * c.spread_mult, slippage_bps=r.slippage_bps * c.slippage_mult,
                   fee_rate=r.fee_rate * c.fee_mult, fee_fixed=r.fee_fixed * c.fee_mult,
                   financing_long=_scale_fin(r.financing_long, c), financing_short=_scale_fin(r.financing_short, c),
                   fee_asset=fa)


def _scale_fin(rate: Decimal, c: CostConfig) -> Decimal:
    """Higher financing sensitivity makes charges larger and credits smaller."""
    if rate == 0 or c.financing_mult == 1:
        return rate
    return rate * c.financing_mult if rate < 0 else rate / c.financing_mult


def settlement_days(rules: VenueRules, ts: datetime) -> int:
    if rules.venue != "alpaca" or rules.settlement_days == 0:
        return rules.settlement_days
    d = ts.date().isoformat()
    return 3 if d < "2017-09-05" else 2 if d < "2024-05-28" else 1


@dataclass(slots=True)
class Fee:
    amount: Decimal
    asset: str            # concrete asset code


def compute_fee(rules: VenueRules, side: str, qty: Decimal, price: Decimal, ts: datetime,
                asset_usd: dict[str, Decimal] | None = None, fee_mult: Decimal = Decimal(1)) -> Fee:
    ins = INSTRUMENTS[rules.symbol]
    notional = qty * price
    if rules.fee_schedule == "us_equity_regulatory":
        if side == "BUY" or qty == 0:
            return Fee(D0, ins.quote)
        d = ts.date().isoformat()
        sec, taf = next((Decimal(s), Decimal(t)) for eff, s, t in reversed(US_EQUITY_FEES) if eff <= d)
        return Fee(ceil_step(sec * notional + taf * qty, CENT) * fee_mult, ins.quote)
    if rules.fee_asset == "received":
        if side == "BUY" and rules.accounting == "spot":
            return Fee(qty * rules.fee_rate, ins.base)
        return Fee(notional * rules.fee_rate + rules.fee_fixed, ins.quote)
    amt = notional * rules.fee_rate + rules.fee_fixed
    if rules.fee_asset == "quote":
        return Fee(amt, ins.quote)
    rates = asset_usd or {}
    return Fee(amt * rates.get(ins.quote, Decimal(1)) / rates[rules.fee_asset], rules.fee_asset)


def round_price(p: Decimal, tick: Decimal, side: str) -> Decimal:
    """Round against the trader: buys up, sells down."""
    q = floor_step(p, tick)
    return q if q == p else (q + tick if side == "BUY" else q)


def executable(rules: VenueRules, quote: Quote, side: str) -> Decimal:
    """Estimated fill price from an executable quote: ask or bid moved by assumed slippage."""
    px = quote.ask if side == "BUY" else quote.bid
    slip = px * rules.slippage_bps / 10000
    if slip == 0:
        return px
    return round_price(px + slip if side == "BUY" else px - slip, rules.price_tick, side)


def sellable(rules: VenueRules, qty: Decimal, price: Decimal, *, reduce_only: bool = True) -> Decimal:
    """Quantity that passes step, minimum quantity and minimum notional. Zero when nothing can be sold."""
    q = floor_step(abs(qty), rules.qty_step)
    if q < rules.min_qty or q * price < rules.min_notional:
        return D0
    return q


@dataclass(slots=True)
class ExitEstimate:
    price: Decimal            # estimated executable price
    qty: Decimal              # quantity the venue would accept
    residual: Decimal         # quantity below venue minimums
    gross_quote: Decimal
    fee_quote: Decimal
    net_quote: Decimal


def exit_estimate(rules: VenueRules, quote: Quote, qty: Decimal, direction: int, ts: datetime,
                  price: Decimal | None = None) -> ExitEstimate:
    side = "SELL" if direction > 0 else "BUY"
    px = price if price is not None else executable(rules, quote, side)
    q = sellable(rules, qty, px)
    f = compute_fee(replace(rules, fee_asset="quote") if rules.fee_asset not in ("quote", "received") else rules,
                    side, q, px, ts) if q else Fee(D0, "")
    gross = q * px
    return ExitEstimate(px, q, abs(qty) - q, gross, f.amount, gross - f.amount if direction > 0 else gross + f.amount)


def round_trip_cost_fraction(rules: VenueRules, notional: Decimal, price: Decimal, ts: datetime) -> dict[str, Decimal]:
    """Estimated entry plus exit costs as fractions of notional. Each component appears once."""
    q = notional / price
    buy, sell = compute_fee(rules, "BUY", q, price, ts, {rules.fee_asset: Decimal(1)}), \
        compute_fee(rules, "SELL", q, price, ts, {rules.fee_asset: Decimal(1)})
    ins = INSTRUMENTS[rules.symbol]
    fee_in = buy.amount * (price if buy.asset == ins.base and rules.accounting == "spot" else 1)
    return {"spread": 2 * rules.half_spread_bps / 10000, "slippage": 2 * rules.slippage_bps / 10000,
            "fees": (fee_in + sell.amount) / notional}


def financing_amount_quote(rules: VenueRules, qty: Decimal, price: Decimal, days: int) -> Decimal:
    rate = rules.financing_long if qty > 0 else rules.financing_short
    return abs(qty) * price * rate * D(days) / 365

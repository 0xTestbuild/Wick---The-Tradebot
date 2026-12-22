# Strategies, forecasts and the extension rule

All settings live in `src/horizonlab/config.py`. They were fixed before the study ran and were not tuned on its results.

## Holding plans

A plan is chosen before entry and never changes because a trade was closed early or late.

| Plan | Intended time | Possible extension | Hard limit | Entry check |
| --- | --- | --- | --- | --- |
| Short term | next session | one session | 7 calendar days | every session |
| Mid term | one calendar month | 7 calendar days | 3 calendar months | first session of a month |
| Long term | twelve calendar months | one calendar month | 13 calendar months | first session of a month |

The review time of a session is the close of the last 30 minute bar that ends at least 30 minutes before the session ends: 15:30 New York for SPY, 16:30 New York for currencies and 23:30 UTC for crypto on a normal day. An early close moves it forward. A target that falls on a closed day moves to the next session, or back when moving on would leave the plan's limit. The dates are fixed once, at the first fill. The optional intraday preset enters early in a session and must be flat at that session's review.

## Signals

Short term plans use 30 minute bars, mid term plans completed daily bars, long term plans completed monthly bars. Only completed bars are used.

| Strategy | Buys when | Leaves early when | Stop |
| --- | --- | --- | --- |
| `ema_adx` | fast average above slow average, price above the fast average, ADX(14) at least 20 | the averages cross back | 4 × ATR(14) short term, 3 × mid term |
| `rsi_bb_reversion` | RSI(14) at most 30 and price below the lower Bollinger Band (20, 2) | price is back at the middle band | same |
| `donchian_breakout` | close above the highest high of the previous 48 bars (short term) or 55 days (mid term) | close below the lowest low of the previous 16 bars or 20 days | same |
| `monthly_trend` | last monthly close above its 10 month average | a monthly close below that average | 6 × 20 day ATR |
| `annual_rebalance` | always, once the 20 day ATR exists | never | 6 × 20 day ATR |

Averages are 16 and 48 bars for short term and 20 and 60 days for mid term plans. Currencies may also be sold short with the mirrored rules. SPY and crypto are bought only.

The router picks the strategy from the market condition. The first match in this order wins: not enough data, high volatility breakout (Donchian), up trend or down trend (EMA and ADX), low volatility range (RSI and Bollinger), otherwise no trade. After a change of strategy it waits three checks before trading the new one. Long term plans use `monthly_trend`, or `annual_rebalance` when the configuration says so.

The Hurst exponent and other indicators are not included. The specification allows them only after an out of sample comparison, and no such comparison was made.

## From signal to order

1. Exits are handled before entries.
2. The size is the smallest of: money at the stop within 2% (short), 6% (mid) or 15% (long) of the allocation's value, free cash including a fee reserve, and the free part of the $10 admission limit with open orders counted.
3. The size is rounded to the venue's steps and checked again. If it is below the venue's minimum, or could not be sold again at the stop price, the trade is skipped.
4. The forecast gain must exceed spread, slippage, fees and financing for the round trip plus an allowance of 5, 25 or 100 basis points by plan. This is the cost gate.
5. When several candidates want the same money, the plan with priority rotates from session to session, then expected net gain per dollar at risk decides, then the symbol.
6. The reservation and the order intent are stored in one database transaction before anything is sent.

Every skipped candidate is stored with its reason and inputs.

## Forecasts

Two models issue a forecast at every scheduled time, whether or not a trade is open.

- **No change**: the price stays where it is.
- **Ridge**: a linear model with a penalty on seven inputs: return since the last close, over 1, 5 and 21 days, volatility over 21 days, and distance from the 50 and 200 day averages. It is trained only on outcomes known at that time. It declines when fewer than the required independent examples exist (250 sessions, 24 months or 3 years).

Horizons are one session, one month, one year, a five bar diagnostic, and separately fitted extra intervals of one session, seven days and one month for extension decisions. A forecast is never changed. Scores are added when the date arrives; a later data correction adds a new score version. The two models are always compared on the same dates.

## Automatic extension

It runs only at a planned exit review. The checks run in this order and the first failure decides.

1. **Safety rules.** Each of these blocks an extension: an exit in progress, an active loss halt, a closed market, a mandatory flat time, an earlier extension, a new date past the hard limit, a review that ran too late, a broken trade reason, an old price, extensions switched off.
2. **Eligibility.** The trade loses money after all costs if sold now, and the price moved in the predicted direction.
3. **Evidence.** A forecast for the extra interval exists, and so do at least 30 independent past errors for it.
4. **Lifetime test.** The whole trade is expected to end above zero.
5. **Benefit test.** Expected gain from waiting minus the 90th percentile of past overestimates, in dollars, must be more than the larger of $0.01 and 0.10% of the position.

An approval moves the exit date once. Size, stop and hard limit stay. Nothing is added to the position. Both choices are valued before the decision and stored; the choice not taken is followed with the same stop and costs and compared when the later date has passed.

Research variants for comparison: `fixed` never extends, `always` extends every eligible loser, `dynamic_any_pnl` applies the same estimate to winners and losers.

## Loss limits

| Limit | Trigger | Effect | Ends |
| --- | --- | --- | --- |
| Daily loss | value at or below 95% of its value at 00:00 UTC | no entries | 24 hours after the first crossing |
| Drawdown | value 15% or more below its highest value | no entries | only with `reset-drawdown`, which records who and why |

Both apply to each allocation and to the whole portfolio. Exits always continue. A restart or an extension clears neither.

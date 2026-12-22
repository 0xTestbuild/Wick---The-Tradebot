# Monthly report. Month to date, March 2026 (UTC)

Demo: $10 per instrument, automatic extensions

- Mode: **OFFLINE DEMO, synthetic prices**
- Money: Money kept separately for each instrument: 7 x $10 (per_instrument_10)
- As of: 2026-03-31 17:30 Santo Domingo (2026-03-31T21:30:00Z)
- Run: `demo-per-instrument`

> Prices in this run are invented by a seeded generator or a fixture. The result says nothing about real trading performance.

## What happened to my money?

- Synthetic replay. You started with $70: $10 for each of 7 instruments. [1]
- On 2026-03-31 17:30 Santo Domingo the total is $78.36, which is +$8.36 (+11.95%) since the start. [2]
- $66.09 is in cash, $11.57 is in 1 open position and $0.70 is in remainders of closed trades that are too small to sell. [2]
- Selling everything at that moment was estimated to leave $77.65 after selling costs, without those remainders. *[estimate]* [2]
- Of the result since the start, +$6.72 is realized and +$1.64 depends on what is still open. [2]
- $0.02 of the cash comes from recent sales and is not settled yet, so it cannot be used for a new purchase. [2]
- Month to date, March 2026 (UTC): -$2.29, from $80.65 to $78.36. [2]

## What did the bot do this month?

- The bot opened 5 trades and closed 6 trades, together -$2.68 over their whole life. [3][4][5][6][7][8]
- 3 exit reviews took place. 0 concerned a losing trade that had moved the right way, and 0 were extended. [1]
- It passed on 187 opportunities. The most common reason, 31 times: the price was not stretched far enough. [9]
- 10 opportunities were skipped because the money was already in use. [10]

## Result by market and holding plan. Month to date, March 2026 (UTC)


| Market | Short term | Mid term | Long term | Total |
|---|---|---|---|---|
| Equities | $0.00 | $0.00 | +$0.45 | +$0.45 |
| Crypto | -$0.07 | $0.00 | -$2.74 | -$2.82 |
| Currencies (FX) | +$0.07 | $0.00 | $0.00 | +$0.07 |
| Total | -$0.0014 | $0.00 | -$2.29 | -$2.29 |

The total equals the change of the whole portfolio in the period (-$2.29).

## Trades closed in this period


| Trade | Instrument | Plan | Strategy | Opened | Closed | Price result | Costs | Net | Exit |
|---|---|---|---|---|---|---|---|---|---|
| T0131 | EUR_USD | Short term | ema_adx | 2026-02-27 | 2026-03-02 | -$0.03 | $0.0022 | -$0.03 | THESIS_BROKEN |
| T0132 | SOL/USDT | Long term | monthly_trend | 2026-03-01 | 2026-03-27 | -$2.72 | $0.02 | -$2.74 | PROTECTIVE_STOP |
| T0133 | EUR_USD | Short term | ema_adx | 2026-03-02 | 2026-03-03 | -$0.02 | $0.0022 | -$0.02 | THESIS_BROKEN |
| T0134 | USD_JPY | Short term | ema_adx | 2026-03-13 | 2026-03-16 | +$0.04 | $0.0019 | +$0.03 | PLANNED_DEADLINE |
| T0135 | EUR_USD | Short term | ema_adx | 2026-03-23 | 2026-03-24 | +$0.05 | $0.0019 | +$0.05 | PLANNED_DEADLINE |
| T0136 | EUR_USD | Short term | ema_adx | 2026-03-24 | 2026-03-25 | +$0.03 | $0.0019 | +$0.03 | PLANNED_DEADLINE |

## What do I hold now?

- SPY long term trade T0106 is open: gained $1.68 so far at the last price; +$1.67 if sold now after estimated selling costs. *[estimate]* [11]
- Its planned exit review is 2026-12-01 16:30 Santo Domingo (15:30 New York). [11]
- If its protective stop were hit from here, about $2.53 more would be lost. A price gap can make it more. *[estimate]* [11]

## Would something simpler have done better?

- Keeping everything in cash would have left $70.00, $8.36 less than this run. *[hypothetical]* [12][13]
- Buying once and holding would have left $94.66, $16.30 more than this run. *[hypothetical]* [14][15]
- Always selling on the original date would have left $78.36, the same as this run. *[hypothetical]* [16][17]
- Extending every eligible loser would have left $78.45, $0.09 more than this run. *[hypothetical]* [18][19]
- Testing extensions for winners and losers alike would have left $78.36, the same as this run. *[hypothetical]* [20][21]

## What did trading cost?

- Since the start, price moves alone earned $11.07. Trading costs took $2.84. [1]
- Of that, $2.02 were fees, $0.19 the gap between buying and selling prices and $0.62 price slippage. The gap and slippage are already inside the prices paid. [1]
- Holding currency positions overnight earned $0.04. [1]
- Dividends added $0.08. [1]
- Exchange rate moves in 16 currency trades lost $0.15 before costs. This is part of the price moves above. [1]
- USDT was valued at exactly $1.00 throughout, so it added no currency gain or loss. That is an assumption. [1]
- On average 23% of the money was invested. The rest waited in cash, where it earned nothing because no interest is assumed. [1]
- Buying once and holding had 96% invested on average. *[hypothetical]* [14]

## Were the forecasts right?

- Next session forecasts: 178 reached their date; the direction was right 50% of the time. The average miss was 1.19%, smaller than the 1.21% from simply assuming no change. [22]
- One month forecasts: 7 reached their date; the direction was right 71% of the time. The average miss was 9.07%, smaller than the 10.41% from simply assuming no change. [22]
- One year forecasts: 7 reached their date; the direction was right 57% of the time. The average miss was 32.71%, smaller than the 36.09% from simply assuming no change. [22]

## Where could my portfolio be next?

- Next session (2026-04-01 16:30 Santo Domingo): $78.37 if the forecasts happen exactly, $78.27 if every position does badly together, $78.48 if every position does well together. *[estimate]* [23]
- In one month (2026-04-30 17:30 Santo Domingo): $78.49 if the forecasts happen exactly, $75.97 if every position does badly together, $81.01 if every position does well together. *[estimate]* [24]
- In one year (2027-03-31 17:30 Santo Domingo): $78.98 if the forecasts happen exactly, $76.46 if every position does badly together, $81.50 if every position does well together. *[estimate]* [25]

The base case assumes the latest recorded forecast for that horizon happens exactly, starting from the current price. Downside and upside move every open position against you, or for you, at the same time, by the 10th or 90th percentile of past forecast errors. A position whose planned exit comes first is sold on that date with estimated selling costs. No new trades and no extensions are assumed. Money in cash stays the same. Markets you do not own add zero. These are scenarios, not odds. No probability is given for the total, because it was never validated.

## Is anything wrong?

- Equity of SOL/USDT is 15% or more below its high of $18.9305. New entries are stopped; exits continue. What clears it: an audited manual reset: python -m horizonlab reset-drawdown. [26]
- SPY is worth $10.1076, above its $10 admission limit, because prices rose. Increases are blocked. Nothing is sold because of this alone. What clears it: exposure at or below the limit. [27]
- Equity of ETH/USDT is 15% or more below its high of $14.2828. New entries are stopped; exits continue. What clears it: an audited manual reset: python -m horizonlab reset-drawdown. [28]
- Equity of BTC/USDT is 15% or more below its high of $10.8817. New entries are stopped; exits continue. What clears it: an audited manual reset: python -m horizonlab reset-drawdown. [29]
- 3 small remainders of closed trades cannot be sold because the venue has a minimum order size. They are counted in the total. [30][31][32]
- The ledger was last checked against the simulated broker on 2026-03-31 17:30 Santo Domingo and matched. [33]

## What happens next?

- 2026-03-31 19:30 Santo Domingo (23:30 UTC): Short term entry scan (every session): Crypto. *[pending]* [1]
- 2026-04-01 15:30 Santo Domingo (15:30 New York): Short term entry scan (every session): Equities. *[pending]* [1]
- 2026-04-01 15:30 Santo Domingo (15:30 New York): Mid term entry scan (first session of the month): Equities. *[pending]* [1]
- 2026-04-01 15:30 Santo Domingo (15:30 New York): Long term entry scan (first session of the month): Equities. *[pending]* [1]
- 2026-04-01 16:30 Santo Domingo (16:30 New York): Short term entry scan (every session): Currencies (FX). *[pending]* [1]
- 2026-04-01 16:30 Santo Domingo (16:30 New York): Mid term entry scan (first session of the month): Currencies (FX). *[pending]* [1]

## How to read this

Sentences without a mark are recorded facts.
- *[estimate]* Calculated by the bot before the outcome was known, or a value that depends on an assumed sale.
- *[hypothetical]* Something that did not happen: a benchmark, or the choice that was not taken.
- *[pending]* The date it depends on has not been reached.

## Records

1. run `demo-per-instrument`
2. snapshot `3640`
3. trade `demo-per-instrument:T0132`
4. trade `demo-per-instrument:T0133`
5. trade `demo-per-instrument:T0134`
6. trade `demo-per-instrument:T0135`
7. trade `demo-per-instrument:T0136`
8. trade `demo-per-instrument:T0131`
9. decision `demo-per-instrument:D004008`
10. decision `demo-per-instrument:D004026`
11. trade `demo-per-instrument:T0106`
12. run `demo-per-instrument-cash`
13. snapshot `18200`
14. run `demo-per-instrument-passive`
15. snapshot `21840`
16. run `demo-per-instrument-fixed`
17. snapshot `7280`
18. run `demo-per-instrument-always`
19. snapshot `10920`
20. run `demo-per-instrument-anypnl`
21. snapshot `14560`
22. forecast book `demo-book`
23. forecast `demo-book:SPY:SESSION_1:ridge:20260331T1930`
24. forecast `demo-book:SPY:MONTH_1:ridge:20260302T2030`
25. forecast `demo-book:SPY:YEAR_1:ridge:20260302T2030`
26. incident `DRAWDOWN_HALT:SOLUSDT`
27. incident `EXPOSURE_ABOVE_LIMIT:SPY`
28. incident `DRAWDOWN_HALT:ETHUSDT`
29. incident `DRAWDOWN_HALT:BTCUSDT`
30. trade `demo-per-instrument:T0001`
31. trade `demo-per-instrument:T0007`
32. trade `demo-per-instrument:T0117`
33. reconciliation `455`

# Metrics

Valuations are taken at 00:00 UTC every calendar day, with the last valid price for closed markets, and at the end of a run. Formulas are in `src/horizonlab/research/metrics.py`.

| Name in the dashboard | Formula | Shown as n/a when |
| --- | --- | --- |
| Net result | total value − starting money | never |
| Net result after estimated selling costs | value if everything were sold at the last bid with slippage and fees − starting money; unsellable remainders count as zero | never |
| Return on starting money | net result ÷ starting money | never |
| Largest fall from a high | largest (1 − value ÷ highest value so far), starting money included | never |
| Closed trades that made money | closed trades with a result above zero ÷ all closed trades; costs included | no closed trade |
| Open trades losing after selling costs | open trades below zero if sold now | never |
| Average result per closed trade | sum of closed results ÷ closed trades | no closed trade |
| Profit factor | sum of gains ÷ sum of losses of closed trades | no losing closed trade |
| Sharpe | mean ÷ standard deviation of daily returns × √365, no risk free rate | fewer than 60 daily returns or no variation |
| Sortino | mean ÷ root mean square of negative daily returns × √365 | fewer than 60 daily returns or no negative day |
| Calmar | yearly growth rate ÷ largest fall | less than a full year or no fall |
| Average share of money invested | average of exposure ÷ value | never |
| Times the money was turned over | traded dollars ÷ average value | no value |
| Realized | money made or lost for good in the period: finished sales, paid fees, received income. Open positions are left out | never |
| Open risk down to the stops | (middle price − stop price) × quantity + estimated selling costs, added over open positions. An estimate: a price gap can make it larger | an open position has no stop |
| Committed | what the quantity still open cost at entry; for a currency pair the size of the position | never |
| This run before costs | total value + recorded fees, spread, slippage − financing | never |

365 is used for every portfolio because every calendar day is valued, so SPY and currency runs have unchanged values on closed days.

**Value.** Spot positions count at the middle price. Currency positions count only their gain or loss, because opening one spends no cash. Exposure of a currency pair is the gross base amount in dollars, counted once.

**Trading costs.** Fees and financing are cash movements. Spread and slippage are already inside the fill prices; they are measured against the middle price, shown separately, and never subtracted a second time. "Price movement alone" is the result between middle prices. Price movement − fees − spread − slippage + financing + dividends = result.

**Reporting period.** The result of a period is the change of each trade's marked result between the period's two ends. It does not depend on the holding plan. The sum over all trades equals the change of the portfolio.

**Forecast scores.** Miss is |actual return − forecast return| in percentage points. Each move is up, down or flat, where flat means within 0.01%. Direction is right when forecast and outcome agree, so very small forecasts lower this figure. "Independent" counts forecasts picked in order so that none starts before the previous one ended. Evidence is "too little" below 30 of these.

**Extension comparison.** Result with the extra time − result of a sale at the original date, same quantity and costs, over finished comparisons only. Unfinished ones are pending and never counted.

**Ranges between approaches.** 5th to 95th percentile of a moving block bootstrap over daily dollar differences: blocks of 21 days, 2,000 repetitions, seed 7.

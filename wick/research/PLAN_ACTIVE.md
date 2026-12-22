# Plan of the activity test, written before any result was seen

2026-12-22. DJ wants robots that trade as often as possible and accepts a very small profit. Question: what is the most active version of each robot that still holds up after costs, on prices that were not used to choose it? The earlier test ([PLAN.md](PLAN.md)) and the frozen studies stay as they are.

**Prices**

- Currencies and US share indices: OANDA hourly candles with their real bid and ask, from 2005. Currencies: EUR/USD, GBP/USD, AUD/USD, NZD/USD, USD/JPY, USD/CHF, USD/CAD. Indices: S&P 500, Nasdaq 100, Dow 30, Russell 2000.
- Crypto: Binance hourly candles from 2017: BTC, ETH, SOL, LTC, LINK, DOGE, AVAX, BCH, UNI, AAVE. These are coins that still trade today, which flatters every rule that buys them.
- Shares: Kenneth French's daily returns of ten US industries, dividends included, as before. Today's large companies would be an unfair choice.

**Periods.** 2023 to 2025 stays out everywhere, as the project's rules demand. The days before a period only fill the averages.

| | Choosing | Testing | Second test |
| --- | --- | --- | --- |
| Currencies, indices | 2006 to 2014 | 2015 to 2022 | 2026 so far |
| Crypto | 2018 to 2020 | 2021 to 2022 | 2026 so far |
| Shares, daily | 1990 to 2009 | 2010 to 2022 | 2026 so far |

The testing years of shares, crypto and the main currencies were looked at once before, with daily rules. That weakens this test a little, and the result page will say so.

**Account.** $1,000, level Balanced: at most 1% of the account lost at a stop, and at most 25% of the account in one trade, so that up to four trades fit side by side. Only purchases, no borrowing. A decision uses completed bars and is carried out at the opening price of the next bar. The stop is watched inside each bar and filled at the stop, or at the opening price if that is worse. Shares have closing prices only: there both happen at the next close. Costs on each side: crypto 0.27%, currencies and indices half of the real gap between bid and ask at that moment and 0.002% more, shares 0.02%. Interest and taxes are left out.

**Rules tried**, all well known, each on 1 hour, 4 hour and daily bars (shares: daily only):

- `rsi2`: buys a short dip, RSI of 2 bars below 10, and sells when it is back above 65. With and without the condition that the price is above its 200 bar average
- `ibs`: buys when a bar closes in the lowest fifth of its range and sells after a close in the highest fifth. With and without the same condition. Not for shares, which lack highs and lows
- `band`: buys below the lower Bollinger Band (20 bars, 2 deviations), sells at the average. With and without the condition
- `break20`, `break55`: buys a new high of 20 or 55 bars, sells below the low of 10 or 20 bars
- `ema`: owns while the 10 bar average is above the 30 bar average and the price is above both, sells when the averages cross back
- `momentum`: owns while the price is above its value 24 bars ago and above its 200 bar average, sells when it is below its value 24 bars ago
- `night`, indices and currencies, 1 hour: buys at 16:00 New York and sells at 09:00 New York on the next trading day. With and without the condition that the price is above its average of 200 days
- `quiet`, currencies, 1 hour: the `band` rule, but it buys only between 17:00 and 02:00 New York

The stop is 4 average bar ranges away on 1 hour and 4 hour bars and 3 on daily bars, except `night`: 3 average daily ranges.

**Who may use what.** Raster: indices, every rule. Nightveil: currencies, the rules that buy a dip, and `quiet` and `night`. Vault Drake: crypto, breakouts, `ema` and `momentum`. Keycap Cat: crypto and currencies together, every rule. Shiftforge: shares, every daily rule. Tux: crypto, currencies and indices together, every rule, and its AI check may block a purchase.

**Choice.** In the choosing years a version counts when it grew after costs over the whole period and in both halves of it. Of those, the three with the most trades go to the testing years. The robot gets the most active of the three that also grew after costs in the testing years. If fewer than three count, only those go on.

**If none holds up**, the robot still gets an active version, for demo money only: of the versions with at least 50 trades a year in the choosing years, the one with the best average result per trade. The page and the app then say plainly that this version lost money in the test.

Everything is published, whichever way it goes: every version, the number of trades, the costs paid, growth and deepest fall, next to buying and holding the same markets. The loss limits stay as they are.

**Added before the testing years were opened.** OANDA's index candles until 2012 carry no gap between bid and ask. They get the usual gap of the first 1,000 candles that have one, about 0.02% to 0.05%, which is wider than today's. Robots with several kinds of markets have different years for each. Their account runs from the first to the last of them, and its "halves" split that time in the middle.

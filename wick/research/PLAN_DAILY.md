# Plan of the daily candle test for the coin bots, written before any result was seen

2026-12-25. The app has no source of four hour coin prices any more whose terms clearly allow a public app. Its source of daily prices is CoinLore. Until a four hour source is found, Keycap Cat and Vault Drake wait. This test shows the owner what the same rules would have done on daily candles. **It chooses nothing by itself:** the owner decides whether the two robots go on with daily candles or wait.

**Compared, each on candles of 4 hours and of a day**

1. The crypto-bot rules, which the owner wants for these bots: breakout of 55 candles, 50 day average, stop of 3 average ranges that follows, 0.5% at risk. Purchases only, because coins bought outright cannot be sold short.
2. Keycap Cat's own rule in the app.
3. Vault Drake's own rule in the app.

No rule is tuned for this test. The candle is the only difference, so 55 candles are 55 days instead of about 9. The own rules use the daily form that `active.py` has had since the first activity test, with a stop of 3 average ranges on days instead of 4 on four hours.

**Prices.** Hourly Binance spot candles of the ten coins, grouped into 4 hours and days that end at midnight UTC. A trade opens at the first price after the candle. Its stop is watched every hour in both versions.

**Periods.** 2018 to 2020, 2021 to 2022, and 2026 to the end of November. 2023 to 2025 are left out. All three periods were looked at before with these rules or close relatives, and a part of the daily results is already known (CRYPTOBOT.md, active_choice.json), so nothing here is fresh evidence.

**Account.** The engine of the practice run (`wick_companion.six`), $1,000, at most a quarter in one trade, no borrowing, 0.27% costs a side, 10% fall limit off as in the last test.

**Reported for every version:** growth a year, deepest fall, trades a week, trades won, costs, and the longest time without a new trade. Holding the ten coins in equal parts stands beside them. All results are published, also the bad ones.

**What it leaves out.** CoinLore's daily prices are averages over exchanges and differ a little from Binance's. The app reads CoinLore's price every minute or so, but it is new only every few minutes, so a real stop can be hit a little later than here.

# The coin bots on daily candles

2026-12-25. Asked because the app has no permitted source of four hour coin prices at the moment, only daily ones. The [plan](../research/PLAN_DAILY.md) was written before the test ran. All numbers: [daily_results.json](../research/daily_results.json). Pretend money on past prices.

Ten coins, $1,000, purchases only, 0.27% costs a side. Growth a year after costs, deepest fall in brackets, then new trades a week.

| Rules | Candles | 2018 to 2020 | 2021 to 2022 | 2026 to November |
| --- | --- | --- | --- | --- |
| crypto-bot rules | 4 hours | +18.3% (8%), 1.1 | +18.0% (16%), 2.7 | +1.0% (17%), 2.0 |
| crypto-bot rules | a day | +7.3% (7%), 0.2 | -0.5% (12%), 0.5 | -0.3% (4%), 0.5 |
| Keycap Cat's own | 4 hours | +38.5% (19%), 1.2 | +37.2% (40%), 2.6 | -5.7% (31%), 2.0 |
| Keycap Cat's own | a day | +12.9% (18%), 0.2 | +46.9% (65%), 0.4 | -7.4% (15%), 0.5 |
| Vault Drake's own | 4 hours | +40.6% (22%), 5.1 | +58.7% (38%), 9.1 | -28.2% (44%), 8.4 |
| Vault Drake's own | a day | +20.6% (15%), 0.6 | +14.3% (35%), 1.2 | +10.7% (11%), 0.6 |
| Holding the coins | | +7.0% (89%) | +72.0% (89%) | -44.1% (54%) |

**What it shows**

- The crypto-bot rules earned less on daily candles in all three periods, and in two of them nothing.
- Daily candles trade far less: with the crypto-bot rules about once in two weeks, and up to 199 days passed without a new trade. Part of the 199 days is the start of 2018, when the prices did not yet reach back far enough.
- Vault Drake's own rule was the exception in 2026. Its daily form is a different rule, though: it compares the price with that of 24 days ago instead of 4. One better period out of three, picked after looking, is no reason to change.
- The four hour rows are the same numbers as in [CRYPTOBOT.md](CRYPTOBOT.md), so the test repeats what was published there.

**What to keep in mind**

- 2023 to 2025 are left out. All three periods had been looked at before, so this is not fresh evidence.
- The coins are ones that still trade today, which flatters every rule that buys them.
- The app would use CoinLore's daily averages, which differ a little from the Binance prices used here.
- None of this shows that a robot will make money in the future.

In version 1.6.1 Keycap Cat and Vault Drake wait. Nothing was changed after this test.

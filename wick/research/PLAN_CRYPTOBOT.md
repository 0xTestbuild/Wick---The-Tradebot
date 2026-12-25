# Plan of the crypto-bot test, written before any result was seen

2026-12-24. The owner asked the bots that trade coins to learn from [sohailk007/crypto-bot](https://github.com/sohailk007/crypto-bot): Keycap Cat, Vault Drake and the coins of Tux Terminal. Pretend money only. The repository shows no licence, so nothing is copied. The rules are written again from their description, in Wick's own engine. Whatever the result, the coins get the core rules, because the owner asked for them. The test decides about the options below and tells the owner what to expect.

**Core rules.** On finished 4 hour candles: long when a candle closes above the highest high of the 55 before it and the last finished daily close is above its 50 day average, short in the mirror case. Entry at the next opening price. The stop is 3 x ATR(14) from the best 4 hour close since the signal, follows it and is never loosened. No profit target. 0.5% of the account is at risk in a trade, and after a loss of 1% in a day no new trade opens.

**First check.** The author's own program, run unchanged on the author's five years (December 2021 to December 2026, BTC, ETH, SOL), to see whether the published table can be repeated. That includes 2023 to 2025. It is one look with somebody else's fixed settings, it chooses nothing, and it is logged in the result page. No version of ours and no present rule of a robot is run on 2023 to 2025.

**Prices.** Binance spot candles of the ten coins that the robots trade, hourly (15 minutes for BTC, ETH and SOL), with volume and taker buy volume, and the real funding payments of its perpetual futures from 2020. Before 2020: 0.01% every 8 hours.

**Periods.** Choosing 2018 to 2020. The author chose the rules on December 2021 to December 2026, so these years are new to them. Testing 2021 to 2022, second test 2026 to the end of November. Both were looked at before with other rules, and lie mostly inside the author's own years, so they are weaker evidence.

**Account.** The engine of the practice run itself (`wick_companion.six`), $1,000, at most a quarter in one trade, no borrowing. The 10% fall limit is off in the test, because it would end most runs early. Costs of a side: 0.27% as in the practice run, and 0.08% (0.06% fee as the author counts, 0.02% slippage) with funding, as on a futures exchange.

**Options, each changed alone against the core**

1. Candles of 15 minutes (three coins), 1 hour, 4 hours, 1 day
2. Without the 50 day average
3. Purchases only, no shorts
4. Leaving below the lowest low of 20 candles instead of the trailing stop (purchases only)
5. 1% at risk instead of 0.5%
6. A daily limit of 3% instead of 1%
7. Taker volume: the breakout candle must have a larger share of taker purchases than the average of the 55 before (smaller for a short)
8. Volume: the breakout candle must have more volume than the average of the 55 before
9. BTC, ETH and SOL only

An option replaces the core's setting only if growth divided by the deepest fall is better in the choosing years and in the testing years, at the costs of the practice run. Option 5 changes the owner's risk and is reported, not adopted. 2026 is reported and chooses nothing.

Beside that, the present coin rules of the three robots run on the same years, with the same engine and the same costs.

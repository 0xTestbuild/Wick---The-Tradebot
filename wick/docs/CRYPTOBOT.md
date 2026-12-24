# What the coin bots learned from crypto-bot

2026-12-24. The owner asked Wick's coin bots to learn from [sohailk007/crypto-bot](https://github.com/sohailk007/crypto-bot): Keycap Cat, Vault Drake and the coins of Tux Terminal. Pretend money only. The [plan](../research/PLAN_CRYPTOBOT.md) was published before our test ran. All numbers: [options](../research/cryptobot_options.json), [robots](../research/cryptobot_robots.json).

The repository shows no licence, so nothing was copied. The rules are written from their description in [trend.py](../companion/wick_companion/trend.py) and run in the engine of the practice run. On BTC, ETH and SOL in 2022 both programs gave the same 221 signals at the same moments with the same stop distance.

## The author's result can be repeated

The author's own program, unchanged, on freshly downloaded prices: 401 trades, 35% won, +98.8R before and +89.0R after fees, worst fall 18.8R. That is exactly the published table for 4 hour candles. The 1 hour and 15 minute rows of the table were not run on those five years.

This one run included 2023 to 2025, with the author's fixed settings. It chose nothing. None of our versions and no present rule of a robot was run on those years.

## What held up and what did not

Ten coins, $1,000, 0.27% costs a side, growth a year after costs, deepest fall in brackets. The author chose the rules on December 2021 to December 2026, so 2018 to 2020 is the only period that is new to them.

| Version | 2018 to 2020 | 2021 to 2022 | 2026 to November | Used |
| --- | --- | --- | --- | --- |
| Core: 4 hours, long and short, 50 day average, stop that follows | +31.8% (10%) | +9.9% (30%) | +17.0% (25%) | yes |
| Candles of 1 hour | +16.5% (21%) | -42.1% (71%) | -48.7% (52%) | no |
| Candles of 15 minutes, three coins | -39.6% (78%) | -56.8% (83%) | -65.4% (62%) | no |
| Candles of a day | +8.1% (9%) | +3.6% (10%) | +10.2% (6%) | no |
| Without the 50 day average | +33.9% (14%) | +10.8% (26%) | +6.3% (29%) | no |
| Purchases only | +18.1% (8%) | +17.7% (16%) | +1.4% (17%) | only where shorts are impossible |
| Purchases only, leaving at the low of 20 candles | +22.2% (11%) | +31.6% (19%) | +11.4% (16%) | no |
| 1% at risk | +65.0% (18%) | +19.8% (44%) | +8.6% (34%) | no |
| Daily limit 3% instead of 1% | +31.9% (10%) | +10.3% (29%) | +16.7% (25%) | yes, it is Wick's present limit |
| Breakout with more taker purchases | +30.2% (10%) | +1.9% (30%) | +17.0% (23%) | no |
| Breakout with more volume | +31.6% (11%) | +11.3% (28%) | +17.2% (23%) | no |
| BTC, ETH and SOL only | +21.3% (5%) | +1.6% (13%) | +8.2% (10%) | no |

- **Fees decide the candle size.** With 0.08% a side, 15 minute candles still lost in all three periods and 1 hour candles in two of them.
- **The 1% daily limit** made no real difference. The plan's rule picked 3% by a hair.
- **Taker volume**, which the author downloads but does not use, did not help.
- Futures costs with real funding payments gave the core +34.3%, +13.0% and +27.0%.

## The robots, their own coin rules beside the new ones

Same years, same engine, same costs, without the 10% fall limit. The coins of a robot alone.

| Coins bought outright, no shorts | 2018 to 2020 | 2021 to 2022 | 2026 to November | Trades a week, 2026 |
| --- | --- | --- | --- | --- |
| Keycap Cat, own rule | +38.5% (19%) | +37.2% (40%) | -5.7% (31%) | 2.0 |
| Vault Drake, own rule | +40.6% (22%) | +58.7% (38%) | -28.2% (44%) | 8.4 |
| Tux Terminal, own rules | +16.3% (10%) | +8.8% (30%) | -10.9% (20%) | 3.6 |
| All three, new rules | +18.3% (8%) | +18.0% (16%) | +1.0% (17%) | 2.0 |

| BTC, ETH, BCH at OANDA's prices, long and short | 2021 to 2022 | 2026 to November | Trades a week, 2026 |
| --- | --- | --- | --- |
| Keycap Cat, own rule | +0.3% (14%) | -5.8% (9%) | 0.6 |
| Vault Drake, own rule | -4.5% (28%) | -13.6% (21%) | 2.5 |
| Tux Terminal, own rule | -6.8% (32%) | -8.2% (17%) | 1.6 |
| All three, new rules | +3.5% (11%) | +5.9% (10%) | 1.2 |

Own rules risk 1% in a trade and the new ones 0.5%, so part of the smaller gains and falls is only the smaller size. Holding a coin at OANDA is charged with 11% a year, an assumption: the practice account shows no rate for coins.

## What changed

- Coins of the three robots, in the practice runs: new rules. Currencies, indices, gold and silver: as before. The other three robots and the hourly OANDA bot: untouched.
- Shorts only in the run on OANDA's prices. Coins bought outright cannot be sold short.
- The app that owners download, its practice mode and its real money mode: untouched.
- Failure handling. Already there: records are written whole or not at all, a missed hour is worked through later, one trade per market. New: a signal that is an hour old or more is left out, and an open trade keeps the rule that began it when the rules change.
- Switch: `python -m wick_companion.six --dir FOLDER --coins trend`, and back with `--coins own`. Results and history stay.

## What to keep in mind

- With the same rule on the same ten coins, Keycap Cat and Vault Drake make the same trades in the run on bought coins, except for trades that were still open at the switch.
- Two of three trades lose. The gain comes from a few long trends.
- With the 10% fall limit, which stops a robot until its owner lets it go on, the new rules on bought coins would have stopped in 2026 with a loss of 8.7%.
- 2021, 2022 and 2026 lie mostly inside the years on which the author chose the rules, and we have looked at them before. They are weak evidence. The coins are ones that still trade today, which flatters every rule that buys them.
- Taxes are left out. None of this shows that a robot will make money in the future.

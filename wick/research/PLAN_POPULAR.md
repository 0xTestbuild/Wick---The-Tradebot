# Plan of the test of popular open source strategies, written before any result was seen

2026-12-22. DJ asked for the strategies of the most starred trading bots on GitHub inside our robots. Stars show how popular a project is, not whether it earns. So every strategy goes through the same test as our own ([PLAN_ACTIVE.md](PLAN_ACTIVE.md)): same prices, costs, account, periods and stops.

**Where they come from** (stars and licences read on 2026-12-22)

| Project | Stars | Licence | What it ships |
| --- | --- | --- | --- |
| [freqtrade](https://github.com/freqtrade/freqtrade) with [freqtrade-strategies](https://github.com/freqtrade/freqtrade-strategies) | 58,208 and 5,736 | GPL-3.0 | The largest collection of example strategies, for crypto |
| [vnpy](https://github.com/vnpy/vnpy) with [vnpy_ctastrategy](https://github.com/vnpy/vnpy_ctastrategy) | 46,838 and 236 | MIT | Eight example strategies, for futures |
| [quant-trading](https://github.com/je-suis-tm/quant-trading) | 11,504 | Apache-2.0 | Classic chart rules as tutorials |
| [gekko](https://github.com/askmike/gekko) | 10,179 | MIT | Indicator strategies, no longer maintained |
| [jesse](https://github.com/jesse-ai/jesse) with [example-strategies](https://github.com/jesse-ai/example-strategies) | 8,935 and 183 | MIT | Example strategies, for crypto |

Other projects with many stars ship no fixed buy and sell rule that could be tested this way: qlib, FinRL and Stock-Prediction-Models train models, ccxt, zipline, Lean and vectorbt are tools, hummingbot earns from quoting both sides of an order book. Freqtrade's own page calls its strategies a starting point, for educational purposes only, not ready to use.

**The rules**, written again from their published code with the settings they ship. Only purchases. `*` needs closing prices only.

| Name | Source | Buys | Sells |
| --- | --- | --- | --- |
| `average`* | freqtrade AverageStrategy | EMA 8 crosses above EMA 21 | crosses back |
| `supertrend` | freqtrade Supertrend | three Supertrends (8 bars x4, 9 x7, 8 x1) point up | three others (16 x1, 18 x3, 18 x6) point down |
| `bbandrsi` | freqtrade BbandRsi | RSI 14 below 30 and close below the lower Bollinger Band | RSI above 70 |
| `adxmomentum` | freqtrade ADXMomentum | ADX above 25, 14 bar momentum up, +DI above 25 and above -DI | the reverse |
| `awesomemacd` | freqtrade AwesomeMacd | MACD above 0 and Awesome Oscillator turns positive | the reverse |
| `hlhb` | freqtrade hlhb | RSI 10 crosses 50 and EMA 5 crosses EMA 10 upwards on one bar, ADX above 25 | the reverse |
| `cluc` | freqtrade ClucMay72018 | close below EMA 50 and 1.5% below the lower band | close above the middle band |
| `cofibit` | freqtrade CofiBitStrategy | open below the EMA 5 of the lows, fast stochastic turns up below 25, ADX above 25 | open above the EMA 5 of the highs, or stochastic crosses 75 |
| `simple`* | freqtrade Simple | MACD above 0 and above its signal, upper band (12) rising, RSI 7 above 70 | RSI above 80 |
| `tdsequential` | freqtrade TDSequentialStrategy | nine closes in a row below the close four bars before, with the low condition | the mirror of it |
| `strategy001` | freqtrade Strategy001 | EMA 20 crosses above EMA 50 on a green Heikin-Ashi bar above EMA 20 | EMA 50 crosses above EMA 100 on a red bar below EMA 20 |
| `sample` | freqtrade SampleStrategy | RSI 14 crosses above 30, TEMA 9 rising below the middle band | RSI crosses above 70, TEMA falling above the middle band |
| `doublema`* | vnpy DoubleMa | average of 10 crosses above that of 20 | crosses back |
| `turtle` | vnpy TurtleSignal, jesse TurtleRules | new high of 20 bars | below the low of 10 bars |
| `macdosc`* | quant-trading MACD oscillator | average of 10 rises above that of 21 | falls below |
| `sar` | quant-trading Parabolic SAR | close moves above the SAR | falls below |
| `ppo`* | gekko PPO | PPO 12/26 is 0.025 above its signal for two bars | 0.025 below for two bars |
| `rsi3070`* | gekko RSI | RSI 14 below 30 | RSI above 70 |
| `connors`* | jesse RSI2 | close above the 200 bar average and RSI 2 at 10 or less | close above the 5 bar average |
| `donchian` | jesse Donchian | close above the high of 20 bars and the 200 bar average | close below the low of 20 bars |
| `golden`* | jesse SMACrossover | average of 50 above that of 200 | below |

**What is different from the originals, and stated wherever they are named.** Our stop and our size replace theirs (their stops are up to 35% away). Their timed profit targets are left out; many were tuned on a few months. Volume filters are not used, and strategies that depend on volume, on 1 to 15 minute tuning or on short selling are not in the list. At 0.27% a side a crypto trade must gain 0.54% to break even, so 1 and 5 minute versions with 1% targets were not tried.

**Who may use what**, limited this time to prices that the app can get: Raster, the four indices, daily, all rules. Shiftforge, ten industries, daily, rules with `*`. Nightveil, seven currencies, daily, rules with `*`. Vault Drake and Keycap Cat, ten coins, 1 hour, 4 hour and daily, all rules. Tux, coins and indices, daily, all rules.

**Choice.** In the choosing years a version counts when it grew after costs over the whole period and in both halves, with at least 10 trades a year. The three with the most trades go to the testing years. A robot gets the most active of these that grew there too, and only if its own rule and the new one together, in one account with one position per market, also grew there. If Drake and Cat would get the same version, Cat takes the next one that passes, if there is one. If none passes, the robot gets none, and we say so.

**Known weakness.** The more versions one tries, the more pass by luck, and this adds many. The testing years were already used once for our own rules. The run with demo money from 2026-12-22 on is the first really new test.

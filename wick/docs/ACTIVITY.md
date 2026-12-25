# How often the robots trade, and what that earned and cost on past prices

2026-12-22. Two tests, each with a plan that was published before its results were seen: our own active rules ([plan](../research/PLAN_ACTIVE.md)) and the strategies of popular open source trading bots ([plan](../research/PLAN_POPULAR.md)). Every version is in [active_choice.json](../research/active_choice.json), [active_results.json](../research/active_results.json), [active_built.json](../research/active_built.json), [popular_choice.json](../research/popular_choice.json) and [popular_results.json](../research/popular_results.json).

Since 2026-12-24 the coins of Keycap Cat, Vault Drake and Tux follow other rules in the practice runs: see [CRYPTOBOT.md](CRYPTOBOT.md). The app still uses the rules below.

**Since app version 1.6.1** the app reads coin prices from CoinLore, which has days but no four hour bars. Tux keeps its tested daily rule. Keycap Cat and Vault Drake wait until four hour prices are back, and shares and index funds wait too. The tables below are unchanged.

**In short**

- Five of the six robots gained after costs in the testing years. In 2026 so far only Shiftforge and Raster gained. Tux and Keycap Cat lost a little, Vault Drake lost much. Nightveil lost in both periods.
- No robot that gained grew more than simply holding the same markets would have. Most fell less on the way down.
- More trades did not mean more money. The busiest crypto versions lost most of the account to costs: Parabolic SAR on hourly bars made 1,440 trades a year and lost 69.5% a year in the choosing years.
- Of 21 strategies from freqtrade, vnpy, quant-trading, gekko and jesse, two held up and were built in: jesse's Connors RSI2 for Shiftforge, and freqtrade's Simple for Raster and Tux. On crypto alone and on currencies none of those that reached the testing years earned money there.

None of this shows that a robot will make money in the future.

## What runs

The practice run uses exactly these rules, with $1,000 of pretend money for each robot. Growth is a year, after costs. The deepest fall is in brackets.

| Robot | Markets | Rule | Testing years | Holding instead | 2026 so far, scaled to a year | Holding instead | Trades a week, 2026 | Costs on $1,000, 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Shiftforge | 20 US shares | Two day RSI dip, and Connors RSI2 | +3.9% (21%) | +11.7% (34%) | +5.6% (7%) | +11.9% (5%) | 2.1 | $10 |
| Raster | 4 US indices | Day closes near its low, and Simple | +3.7% (17%) | +8.7% (34%) | +6.4% (7%) | +6.8% (13%) | 1.9 | $4 |
| Tux Terminal | 10 coins, 4 indices | The same above the 200 day average, and Simple | +3.4% (32%) | not comparable | -4.9% (16%) | -26.9% (37%) | 3.7 | $48 |
| Keycap Cat | 10 coins | New high of 55 four hour bars | +36.1% (38%) | +73.7% (89%) | -2.2% (28%) | -40.3% (53%) | 1.9 | $65 |
| Vault Drake | 10 coins | Four day momentum, four hour bars | +48.9% (39%) | +73.7% (89%) | -26.9% (45%) | -40.3% (53%) | 8.1 | $245 |
| Nightveil | 7 currency pairs | Two day RSI dip above the 200 day average | -0.9% (9%) | -1.0% (12%) | -2.3% (3%) | -1.2% (3%) | 0.8 | $10 |

Testing years: shares 2010 to 2022, indices and currencies 2015 to 2022, crypto 2021 to 2022. Tux's run from 2015, with crypto from 2021.

**Nightveil has no rule that earned its costs.** It runs with demo money because the owner wants to see it trade. The faster its currency rules traded, the more they lost: 2% to 18% a year.

## The second strategies from popular bots

| Robot | Added | Its own rule alone, testing years | With the second one | Own rule alone, 2026 | With the second one |
| --- | --- | --- | --- | --- | --- |
| Shiftforge | Connors RSI2, from jesse | +3.8% (22%), 92 trades a year | +3.9% (21%), 92 | +5.9% | +5.6% |
| Raster | Simple, from freqtrade | +5.3% (15%), 128 | +3.7% (17%), 119 | +4.7% | +6.4% |
| Tux Terminal | Simple, from freqtrade | +2.9% (15%), 110 | +3.4% (32%), 120 | -7.7% | -4.9% |
| Vault Drake, Keycap Cat | none | the three candidates lost 3% to 27% a year in the testing years and about 45% in 2026 | | | |
| Nightveil | none | the only candidate lost 0.8% a year in the testing years | | | |

They were built in because the plan's rule said so, not because they are clearly better. Connors RSI2 hardly changes anything, because it is a stricter version of the dip rule that Shiftforge already had. Simple made Raster worse in the testing years and better in 2026. For Tux it earned slightly more and doubled the deepest fall. The second trade in a market is left out while the first is open, and both rules share the same money, so two rules do not make twice as many trades.

## Where the strategies come from

Our rules were written from the published ideas: Larry Connors' two day RSI, the position of the close in the day's range, and breakouts of a price range as the Turtle traders used them. The second strategies were written again from the code of these projects, with the settings they ship:

- [jesse example-strategies](https://github.com/jesse-ai/example-strategies), RSI2 by FengkieJ. MIT, Copyright (c) 2020 jesse-ai
- [freqtrade-strategies](https://github.com/freqtrade/freqtrade-strategies), Simple by Gert Wohlgemuth. GPL-3.0

Tested but not used: strategies of [freqtrade](https://github.com/freqtrade/freqtrade) (GPL-3.0), [vnpy_ctastrategy](https://github.com/vnpy/vnpy_ctastrategy) (MIT, Copyright (c) 2015-present, Xiaoyou Chen), [quant-trading](https://github.com/je-suis-tm/quant-trading) (Apache-2.0) and [gekko](https://github.com/askmike/gekko) (MIT, Copyright (c) 2014-2017 Mike van Rossum).

Size, stop and loss limits are Wick's own and the originals' timed profit targets are left out. So a bad result here says nothing about the original project, and none of these projects has checked or endorsed Wick.

## In the app and on the robot

The app follows the same rules as the practice run, with these differences:

- It trades only while it runs, with one bot on duty at a time. It buys after your approval (Ask me first) or by itself (Trade for me). Sales by the stop, the rule or the planned end need no approval.
- Nightveil watches the four pairs that are quoted in dollars. The European Central Bank gives one price a day without high and low, so the stop uses twice the average move from close to close.
- Raster and Tux use the index funds SPY, QQQ, DIA and IWM instead of the indices. Prices of funds and shares are switched off since version 1.6.1.
- After a sale, the same market is bought again only after a new bar.
- One trade gets at most 12.5, 25 or 50% of the account at Safe, Balanced and Aggressive. The test used 25%.

## What to keep in mind

- **Three rules differ from the first test's own pick.** That pick was four hour bars for Raster, currencies in Keycap Cat's list and currencies in Tux's. The app gets no four hour prices of indices and no highs and lows of currencies, so Raster uses daily bars and the other two trade no currencies. This was decided after the results were seen, which makes those three results weaker evidence.
- The testing years were used three times: by the older daily rules, by these rules and by the popular ones. 260 versions were compared in the choosing years. With so many, some pass by luck.
- The daily loss limit and the fall limit were not part of the test. At the Balanced level, new trades stop after a fall of 10%, so Vault Drake and Keycap Cat would have been stopped early, before some losses and before some gains.
- The coins are ones that still trade today, which flatters every rule that buys them. Shiftforge was tested on ten industries, not on its twenty companies.
- 2023 to 2025 is missing, because the project's rules forbid trying settings on those years again.
- Tux's AI check could block purchases in the test. It made results slightly worse: +1.3% instead of +2.9% a year with its own rule. So it gives an opinion and does not block unless the owner switches that on.
- Interest, taxes and the fees of a real broker beyond the assumed ones are left out. Costs per side: crypto 0.27%, shares 0.02%, currencies and indices half of the real gap between bid and ask and 0.002%.

Make the numbers again: `python wick/research/active_test.py choose | final | built` and `python wick/research/popular_test.py choose | final`. The prices must be downloaded first with `fetch_hours.py`; they are not in the repository.

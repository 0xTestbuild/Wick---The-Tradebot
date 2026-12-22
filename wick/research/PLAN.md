# Plan of the bot test, written before any result was seen

2026-12-22. Question: can the six daily rules lose less and grow more, after costs, without fooling ourselves?

**Prices.** Currencies: ECB reference rates since 1999. Crypto: Binance daily prices since 2017. Shares: Kenneth French's daily returns of the whole US market and of ten US industries since 1926, dividends included. The market stands in for SPY (Raster). The ten industries stand in for Shiftforge's five companies, because testing five companies that are known today as winners would flatter any rule.

**Periods.**

| | Choosing | Testing, once |
| --- | --- | --- |
| Shares | 1927 to 1989 | 1990 to 2022 |
| Currencies | 1999 to 2012 | 2013 to 2022 |
| Crypto | 2018 to 2020 | 2021 to 2022 |

2026 so far is a second test for all. 2023 to 2025 is left out everywhere: the project's frozen studies used those years, and its rules forbid trying settings on them again. That leaves out strong years for shares and Bitcoin, for the bots and for buying and holding alike.

**Account.** $1,000, level Balanced as in the app. A decision uses completed days only and is carried out at the next day's closing price. Stops are checked at closing prices. Costs for each purchase or sale: crypto 0.30%, shares 0.02%, currencies 0.01%. Idle cash earns nothing, as in the app. The loss limits that need the owner are not simulated.

**Variants, the same for all six.**

- `now`: the rule as it is, with the AI veto
- `no-ai`: the same without the AI veto. For information, never chosen
- `hold`: no planned end. A trade ends by its stop or when its rule is broken
- `cash200`: buys only above the 200 day average, otherwise stays in cash
- `record`: buys only if the rule's last trades on that market (at least 10, at most 40) gained on average after costs. With fewer than 10 it may buy
- `hold+cash200`: both
- `trend200`: replaces the rule by "own it while a month closed above the 10 month average"

**Choice.** For each bot, the variant with the best yearly growth divided by yearly swing in the choosing years.

**Adoption.** Only if, in the testing years, the chosen variant grew more than `now` and its deepest fall was at most one percentage point deeper. Otherwise the rule stays. All results are published, whichever way they go, next to cash, Treasury bills, and buying and holding the same markets in equal parts.

If nothing beats cash in testing, the page says so.

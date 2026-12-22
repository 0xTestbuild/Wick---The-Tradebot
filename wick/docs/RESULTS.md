# What the bots did on past prices

2026-12-22. The plan, with its periods, costs and rules for a change, was written and published before the later years were looked at: [research/PLAN.md](../research/PLAN.md). All numbers are in [research/results.json](../research/results.json), and [research/bots_test.py](../research/bots_test.py) makes them again.

**In short**

- No bot grew more than buying and holding shares. Shiftforge's rule grew 5.6% a year against 10.1%, and its deepest fall was 23% against 50%.
- Raster's rule grew 2.4% a year, no more than Treasury bills. At the Balanced level it had only about a fifth of the money invested.
- On currencies every bot lost money after costs in the testing years, also after the change. Buying and holding lost more.
- On crypto, Vault Drake grew 12.5% a year with a deepest fall of 7%. Buying and holding grew far more and fell by 95% on the way. Two years and 23 trades are too few to rely on.
- Of seven variants, one change passed: Keycap Cat and Nightveil now buy only above the 200 day average, and they keep a trade while its rule holds. It mostly makes them lose less by staying in cash. Tux changed too, but not by the plan's own test: see below. The other three keep their rule.
- After the change Nightveil bought 3 times in ten years. Tux's old AI rule almost never earned enough trust to buy: over the app's own price history since 2021 it did not buy once.
- The AI veto helped Shiftforge a little in the testing years (5.6% against 5.0% a year without it) and made almost no difference elsewhere.

None of this shows that a bot will make money in the future.

## Testing years

Growth a year after costs, and deepest fall in brackets. Shares 1990 to 2022, currencies 2013 to 2022, crypto 2021 to 2022.

| Bot | Rule before | Variant chosen on older years | Built in | Buy and hold |
| --- | --- | --- | --- | --- |
| Shiftforge, on ten US industries | +5.6% (23%) | `record` +4.8% (23%) | no | +10.1% (50%) |
| Raster, on the US market | +2.4% (7%) | `cash200` +2.3% (6%) | no | +9.8% (55%) |
| Nightveil, currencies | -0.9% (13%) | `hold+cash200` -0.2% (2%) | yes | -3.1% (34%) |
| Tux, Bitcoin and Ether | +1.1% (1%) | `trend200` +4.1% (10%) | yes, outside the plan | +5.0% (77%) |
| Tux, euro | -0.4% (4%) | `trend200` +0.4% (5%) | yes, outside the plan | -2.2% (31%) |
| Keycap Cat, Bitcoin | +0.1% (7%) | `hold+cash200` +3.3% (3%) | yes | -24.9% (77%) |
| Keycap Cat, euro and pound | -2.0% (25%) | `hold+cash200` -0.9% (12%) | yes | -2.6% (34%) |
| Vault Drake, crypto | +12.5% (7%) | `hold` +27.7% (15%) | no | +59.5% (95%) |

Treasury bills grew 2.5% a year from 1990 to 2022. Which choices failed the plan: Shiftforge's and Raster's grew less than the old rule. Tux's (on crypto) and Vault Drake's grew more, but their deepest fall was more than one percentage point deeper.

**Tux.** Its chosen variant grew more on crypto, but failed the plan's limit for the deepest fall (10% instead of 1%). It was built in all the same on 2026-12-22, because a bot that never buys is of little use: `trend200`, the 10 month trend rule, with the AI check able to block a purchase. In 2026 so far it did worse than the old rule, which did nothing. This is a product choice, not a finding.

## 2026 so far, second test

Growth is scaled to a year. Shares until October, crypto until November, currencies until 21 December.

| Bot | Rule before | Variant chosen on older years | Built in | Buy and hold |
| --- | --- | --- | --- | --- |
| Shiftforge, on ten US industries | -2.0% (10%) | `record` -3.1% (13%) | no | +13.5% (5%) |
| Raster, on the US market | -1.0% (3%) | `cash200` -1.2% (3%) | no | +12.6% (9%) |
| Nightveil, currencies | -2.2% (3%) | `hold+cash200` +0.7% (0%) | yes | -5.8% (9%) |
| Tux, Bitcoin and Ether | +0.0% (0%) | `trend200` -2.6% (4%) | yes, outside the plan | -41.6% (46%) |
| Tux, euro | +0.0% (0%) | `trend200` -1.1% (2%) | yes, outside the plan | -8.9% (11%) |
| Keycap Cat, Bitcoin | -1.0% (2%) | `hold+cash200` +0.5% (1%) | yes | -35.4% (40%) |
| Keycap Cat, euro and pound | -4.1% (6%) | `hold+cash200` -4.8% (6%) | yes | -7.0% (9%) |
| Vault Drake, crypto | +0.5% (3%) | `hold` -3.3% (6%) | no | -43.0% (50%) |

Here the change made Keycap Cat slightly worse on currencies and better on Bitcoin.

## What to keep in mind

- 2023 to 2025 is missing, because the project's rules forbid trying settings on those years again. They were strong years for shares and Bitcoin, so buying and holding looks weaker here than it was, and trend rules may too.
- The industries' returns before about 1980 look smoother than one could have traded, because small shares traded rarely. This flatters Shiftforge's rule in the choosing years.
- Industries are calmer than single companies. Shiftforge was not tested on its five companies, because choosing today's winners would be unfair.
- Trades use closing prices. The loss limits that need the owner, taxes, and interest on currencies were left out.
- "How sure" in the app counts trades on the prices that the app downloads, 2023 to 2025 included. It is shown to the owner and was not used to change a rule.

## Sources

[ECB euro reference rates](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html), [Kenneth R. French data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), and the [Binance public archive](https://github.com/binance/binance-public-data), licensed for personal and research use (CC BY-NC-SA 4.0). The prices are not in this repository.

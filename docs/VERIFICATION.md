# Verification matrix

Checked on 2026-12-22. Times are UTC.

| Status | Meaning |
| --- | --- |
| **PASSED** | Checked, and the result was as required |
| **FAILED** | Checked, and the result was wrong |
| **SKIPPED** | Could have been checked but was not |
| **UNVERIFIED** | Could not be checked here. Never counted as a success |

| Area | Result in one line |
| --- | --- |
| Software | PASSED: 298 of 298 tests at 14:57, in a clean copy unpacked from the package, without network. With shadow mode added: 314 of 314 at 15:59, in the repository folder. With $100 for each currency pair: 325 tests at 19:30, see below. With $1,000 for each coin on the control page: 343 tests at 23:50 |
| Shadow mode | Runner PASSED against simulated servers. On live Binance prices the connection and a daily decision PASSED, a trade is UNVERIFIED. OANDA and Alpaca prices UNVERIFIED |
| Historical performance | BTC/USDT and EUR_USD checked, SPY UNVERIFIED. BTC/USDT: buy and hold did better than the bot. EUR_USD: no approach clearly beat cash |
| External connectivity | Public data and OANDA Practice PASSED. Alpaca answers but needs a key. The Binance testnet refuses this location |
| Authenticated paper orders | OANDA Practice PASSED for the order check and for the bot's daily decision, which was not to trade. No order sent by the bot itself has been seen there yet. Alpaca and Binance UNVERIFIED |
| Forecast maturity | Demo, BTC/USDT and EUR_USD forecasts scored. Too few independent yearly outcomes to judge |

## 1. Software

Run `bash run_tests.sh`. Broker behaviour is tested against simulated servers (`tests/fakes.py`), so a pass here says nothing about a real broker.

| Requirement | Status | Evidence | Time |
| --- | --- | --- | --- |
| Case 1: right direction, losing trade, exact dollar results | PASSED | `test_case1_2_3_trades.py`, checked against hand calculated amounts in `tests/expected/acceptance.json`; wording and every amount on screen in `test_reporting.py`, `test_dashboard.py` | 14:57 |
| Case 2: loss caused by fees, justified extension | PASSED | `test_case1_2_3_trades.py`, `test_extension_policy.py` | 14:57 |
| Case 3: same evidence with two futures; refusals; blocks | PASSED | the same files; both endings on the Extension review page in `test_dashboard.py` | 14:57 |
| Case 4: holding plans, calendars, reporting periods | PASSED | `test_case4_calendars.py`, `test_reporting.py` | 14:57 |
| Case 5: money limits, partial fills, remainders, ownership | PASSED | `test_case5_capital.py`, `test_costs_and_actions.py` | 14:57 |
| Case 6: lost replies, restarts, several writers, halts, migration and restore | PASSED | `test_case6_recovery.py`, `test_paper_runner.py` | 14:57 |
| Case 7: no future data in decisions, training or reports | PASSED | `test_case7_leakage.py`, `test_reporting.py` | 14:57 |
| Case 8: fresh demo without keys or network, filters, drill down | PASSED | clean copy in a network namespace without a route: demo built and tests run at 14:58; dashboard opened there in Chromium and showed $78.36 at 13:48 | 13:46 to 14:58 |
| Dashboard writes nothing and sends no order when refreshed | PASSED | `test_dashboard.py`: database bytes unchanged, no connection opened, no order at the simulated broker | 14:57 |
| Dashboard contacts no other host | PASSED | Chromium session with filter, drill down, download: 0 requests to other hosts | 13:43 |
| Live trading refused | PASSED | `test_paper_runner.py`: each missing condition alone refuses; command `live` refuses for all three venues | 13:49 |
| Failure of the language model leaves the report intact | PASSED | `test_wording.py`, with simulated provider replies | 14:57 |
| Real call to a language model provider | SKIPPED | optional; needs the owner's key and choice of model | |
| Ledger audit of the demo | PASSED | `audit`: no problem in 295,743 checks | 14:58 |
| Every command in the README | PASSED | run in the clean copy; paper commands stop with UNVERIFIED because no keys exist | 13:46 to 13:57 |
| Dashboard with the OANDA paper records and the EUR_USD study | PASSED | all seven views opened for both without an error; `audit` found no problem in 143,086 checks of the study records and 11 of the paper records | 14:55 |
| Look of the dashboard | PASSED | all seven views in light mode, two in dark mode, two at phone width, inspected in Chromium screenshots; the pages changed later were inspected again, and all seven opened without an error | 13:30 to 14:26 |
| Dashboard in Safari, Firefox, or with a screen reader | SKIPPED | only Chromium was used | |
| Windows and macOS | UNVERIFIED | only Linux with Python 3.13 was available | |

**Changed at 14:10 to 14:21, after comparing each page with the specification again.** Only the pages and written reports changed. The trading engine and the study code are the same as at 13:25 (fingerprint `b6f20a8b35723e19`), so section 2 still holds.

- Case 1 now states the early sale, the $0.04 price loss, the $0.02 of costs and both forecast misses. Before, the text said only that $10 became $9.94, and the report wrongly said that no forecast was stored.
- The Overview leads with the value if sold now, the change and realized result of the chosen period, the open risk and the next decision.
- The grid of markets and plans can be clicked and shows committed money, pending forecasts and the next deadline.
- The forecast table shows target, provisional move, miss and the miss of assuming no change.
- The extension page shows the compared date, the extra time, the safety rules and trades missed while waiting.
- The cost page shows the result before costs, exchange rate moves and how much money waited in cash.

**Added at 14:49 to 15:00, after an OANDA practice token was connected.** A separate study for one market, its report, and labels for its records in the dashboard. The trading engine and the study code are unchanged.

**Added at 15:59: the shadow mode runner.** Live prices with a simulated account. All 314 tests passed. The trading engine and the study code are unchanged (same fingerprint), so section 2 still holds.

| Shadow mode | Status | Evidence | Time |
| --- | --- | --- | --- |
| Entry, restart, planned exit and matching records for all three venues; protective stop on Binance prices | PASSED, simulated servers | `test_shadow_runner.py` | 15:59 |
| No order leaves: the servers saw only GET requests, and POST, PUT, PATCH and DELETE are refused before sending | PASSED, simulated servers | `test_shadow_runner.py` | 15:59 |
| Fill price and fee against a hand calculation; no fill beyond the limit, after the window, at a stale price or in a closed market | PASSED | `test_shadow_runner.py` | 15:59 |
| Own database and keys, never the paper or live keys | PASSED | `test_shadow_runner.py` | 15:59 |
| Dashboard and daily report with shadow records | PASSED | all seven views opened without an error in Streamlit's test tool, not looked at in a browser | 15:59 |
| Shadow mode on real Binance prices, simulated account | connection PASSED, trades UNVERIFIED | run through the control page: prices kept changing, records matched twice, no trade because no decision time fell in that period | 19:54 |
| Daily decision on live Binance prices, simulated account, $10 per coin | PASSED, no trade | control page across 23:30: BTC, ETH and SOL reviewed, each had a signal and was refused as BELOW_VENUE_MINIMUM. Records matched, no order sent | 23:30 |
| Same with $1,000 per coin, now the default of the control page | start PASSED, decision and trade UNVERIFIED | the run started on live prices, records matched. The next decision is 2026-12-23 23:30 | 23:45 |
| Control page trades by itself unless the owner chooses Ask me first; the choice stays after a reload and a restart; a waiting trade is entered when Trade for me is pressed | PASSED, practice market and simulated OANDA server | `test_console.py`, and the page in Chromium. All 354 tests passed | 2026-12-23 04:00 |
| Shadow mode on real OANDA or Alpaca prices | UNVERIFIED | no key here | |

**Added at 19:32: the `webdata` command.** It writes one run as JSON for a private web page. All 315 tests passed. The trading engine and the study code are unchanged (same fingerprint), so section 2 still holds. The page itself is not in this repository. It was opened in Chromium with the demo records, in light and dark mode and at phone width. With OANDA paper records it is UNVERIFIED.

**Added at 20:05: the control page, command `console`.** All 324 tests passed, 9 of them new. The trading engine and the study code are unchanged (same fingerprint).

| Part | Status | Detail |
| --- | --- | --- |
| Pause, resume, stop, wrong password refused, on live Binance prices with simulated money | PASSED, 19:54 | no trade came up in that run |
| Approve, decline, repeated press, close | PASSED on invented prices | 50 previews answered in the practice market, no order sent twice, audit without contradictions |
| The same over a simulated OANDA practice server | PASSED | simulated, so it proves nothing about OANDA |
| Page in Chromium, dark, desktop and phone width | PASSED | practice market only |
| Control page on the real OANDA practice account | UNVERIFIED | no key here |

**Added at 20:50: side sections, trading styles and the real market on the control page.** All 328 tests passed, 4 of them new. Same fingerprint.

| Part | Status | Detail |
| --- | --- | --- |
| Trading styles | PASSED on invented prices | smaller size and loss stop checked against the bot's full size, audit without contradictions |
| Real market prices from Binance and the European Central Bank | PASSED, 20:38 and 20:42 | both answered, shown with source and time. Not used by the bot |
| Stock prices | UNVERIFIED | no key here |
| Live account tab | switched off | holds no button and no field |

**Added at 22:20: the bot's bottom line on the control page.** All 329 tests passed, 1 of them new. Same fingerprint. The words BUY NOW, HOLD, SELL, WAIT and PAUSE were each seen in the practice market with invented prices. On live prices UNVERIFIED, because no decision time fell in a run of the control page yet.

**Added at 22:45: everything merged.** The $100 default, the control page, the Wick app and robot program, and the robot shells in one tree: all 340 tests passed, same fingerprint, so section 2 still holds. The tests in `wick/` passed on the same tree. One gap was found and closed at 22:50: `console oanda --paper` used $10 for each pair. It now continues the same $100 run as `paper oanda`. After that change all 341 tests passed.

**Added at 23:26: the hourly bot for OANDA Practice.** All 349 tests passed, 8 of them new, same fingerprint. Against a simulated OANDA its 150 hourly starts bought and sold in the same hours as the tested rule. Together with the $1,000 of the simulated control page, merged at 23:55, all 351 tests passed.

**Added at 23:01: $1,000 for each currency pair on OANDA Practice**, instead of $100. All 341 tests passed, same fingerprint, so section 2 still holds. The larger amount has not been used on the real practice account yet.

**Added at 19:30: $100 for each currency pair on OANDA Practice.** The full run of 325 tests at 19:29 had 9 failures in `test_shadow_runner.py`, caused by a missing import. After the fix that file passed; the other tests had passed and were not repeated. New tests cover a position above $10 and within $100, its exit, the separate ledger, a refused change of amount and an account that is too small. The trading engine and the study code are unchanged (same fingerprint), so section 2 still holds.

The Hurst exponent is not included, because no out of sample comparison was made for it.

## 2. Historical performance

Full tables: [HISTORICAL_RESULTS.md](HISTORICAL_RESULTS.md) for BTC/USDT and [HISTORICAL_RESULTS_EURUSD.md](HISTORICAL_RESULTS_EURUSD.md). Settings, data fingerprints and splits: `config/study_manifest.json` and `config/study_manifest_eurusd.json`.

| Question | Status | Result | Time |
| --- | --- | --- | --- |
| BTC/USDT, 2023 to 2025, $10 | checked | cash $10.00, buy and hold $51.88, bot $23.25 | 13:25 |
| BTC/USDT, 2023 to 2025, $1,000 | checked | cash $1,000.00, buy and hold $5,234.40, bot $1,484.56 | 13:25 |
| BTC/USDT: does the bot beat buying once? | **no** | it ended far lower, with a smaller largest fall (19% against 32%) | 13:25 |
| Do automatic extensions help? | **no evidence** | none was approved in either study, so the result equals the fixed deadline | 13:25, 14:53 |
| Does extending every eligible loser help? | **no** | $1,000 base: two cases on BTC/USDT, together -$1.86, and one on EUR_USD, -$0.67. All worse, too few to generalise | 13:25, 14:53 |
| EUR_USD, 2023 to 2025, $10 | checked | cash $10.00, buy and hold $10.08, bot $10.10 with one trade | 14:53 |
| EUR_USD, 2023 to 2025, $1,000 | checked | cash $1,000.00, buy and hold $1,008.59, bot $1,011.29 | 14:53 |
| EUR_USD: does the bot beat cash or buying once? | **not shown** | the ranges of both differences include zero. The order of bot and buy and hold turns around at the financing rate OANDA quotes today | 14:53 |
| EUR_USD: the bot's one trade against the raw candles | PASSED | bought 8 at 1.12883 on 2025-05-01, sold at 1.14442 on 2025-06-02; $0.1247 minus $0.0214 financing is $0.1033 | 14:54 |
| SPY | UNVERIFIED | history needs an Alpaca paper key | |
| Fresh evaluation period, BTC/USDT | not met | 2023 to 2025 was evaluated twice, because two accounting errors were fixed after the first time. No setting was changed | 13:04, 13:24 |
| Fresh evaluation period, EUR_USD | met | settings frozen at 14:52:26, then evaluated once | 14:52 |

**Reproduced, BTC/USDT.** At 13:52 the whole history was downloaded again from Binance's official host into a clean copy, and the frozen evaluation was repeated with the same code. All 98 runs and 337,788 stored values were identical to the published ones. This repeat was a check of the software. It is no new evidence about the strategy.

**EUR_USD history.** 124,380 half hour candles from OANDA, 99.86% of the expected bars. At 14:56 it was downloaded a second time and matched the frozen fingerprint exactly. The evaluation was not repeated, so the final period has been looked at once.

**Another program on the same years, 2026-12-24.** The five year test of github.com/sohailk007/crypto-bot was repeated once with its author's program and fixed settings on BTC, ETH and SOL, December 2021 to December 2026: 401 trades, +89.0R after fees, as published. That includes 2023 to 2025. No rule or setting of this project was run or chosen on those years. Details: [wick/docs/CRYPTOBOT.md](../wick/docs/CRYPTOBOT.md).

## 3. External connectivity

Read only requests, without a key except for OANDA. Raw result of the public ones: [evidence/public_connectivity_2026-12-22.json](evidence/public_connectivity_2026-12-22.json).

| Check | Status | Detail | Time |
| --- | --- | --- | --- |
| Binance public archive | PASSED | three sample months from the official host match their published SHA-256 | 13:49 |
| Binance public prices through the project's adapter | PASSED | 336 candles of December 2025 equal the archive | 13:49 |
| Assumed trading rules of BTC, ETH and SOL | PASSED | price step, size step and smallest order equal Binance's production rules | 13:49 |
| Alpaca paper and data servers | reachable, UNVERIFIED | HTTP 401, a key is needed | 13:49 |
| OANDA practice server, with a token | PASSED | dollar account with netting, trading allowed, three currency pairs tradable, live quotes, 144 completed bars each. [Raw result](evidence/oanda_practice_connection_2026-12-22.json) | 14:49 |
| Binance spot testnet | UNVERIFIED | HTTP 451, "Service unavailable from a restricted location". This was not worked around | 13:49 |
| A key that the broker rejects is never reported as success | PASSED | placeholder keys against the real servers: result `ok: false`, exit code 2 | 13:49 |

## 4. Authenticated paper orders

| Venue | Status | Reason | How to check |
| --- | --- | --- | --- |
| Alpaca Paper | UNVERIFIED | no paper account key | `paper alpaca --check`, then `--order-check` |
| Binance Spot Testnet | UNVERIFIED | no key, and the location is refused | `paper binance --check`, then `--order-check`, from a permitted location |
| OANDA Practice: order check | PASSED, 14:49:58 to 14:50:01 | a resting order was accepted and cancelled; 8 units of EUR_USD bought and sold back; nothing left open; cost about $0.001 of demo money. [Raw result](evidence/oanda_practice_orders_2026-12-22.json) | `paper oanda --order-check` |
| OANDA Practice: bot connected for 90 seconds | PASSED, ended 14:52 | prices usable, records matched the account twice, no order because no decision time fell in that period. [Raw result](evidence/oanda_practice_run_2026-12-22.json) | `paper oanda --minutes 1.5` |
| OANDA Practice: the kind of order the hourly bot sends | PASSED, 23:23 | one unit of EUR_USD bought with a stop held by OANDA and closed again. The stop disappeared with it, nothing was left open. Sent by hand, not by the bot | see `hourly` |
| OANDA Practice: a trade of the hourly bot itself | UNVERIFIED | none yet | `hourly`, once an hour |
| OANDA Practice: a run with $1,000 for each currency pair | UNVERIFIED | the read only check of the account passed at 22:49: three pairs tradable, live quotes, nothing open. No run has taken place yet | `paper oanda --check`, then `paper oanda --minutes 60` |
| OANDA Practice: daily decision on live prices | PASSED, 21:18 to 21:53 | at 21:30 the bot reviewed EUR_USD, USD_JPY and GBP_USD and skipped all three with the recorded reason `NOT_STRETCHED` (price not far enough from its average). No order was sent, $30.00 stayed in cash. The records matched the account 9 times, no price feed error, `audit` found no problem in 47 checks. [Raw result](evidence/oanda_practice_evening_run_2026-12-22.json), whose count of 11 includes the 2 matches of the 90 second run | `paper oanda --minutes 60`, started before 16:30 New York |
| OANDA Practice: an order the bot sends itself, its stop and its planned exit | UNVERIFIED | the bot has not yet found a trade that passes its rules in a run | the same command on other days |

Each check writes a dated JSON file with every state the broker reported to `var/verification/`. No live order was ever placed and no live key was requested.

## 5. Forecast maturity

| Forecasts | Status | Detail |
| --- | --- | --- |
| Demo, invented prices | scored where due | the example report shows 178 session, 7 month and 7 year outcomes; later ones are pending |
| BTC/USDT, one session, seven days, one month | scored | not measurably better than assuming no change |
| BTC/USDT, one year | scored, too few | only 2 outcomes do not overlap |
| EUR_USD, one session and one month | scored | no clear difference from assuming no change |
| EUR_USD, seven days | scored | measurably worse than assuming no change |
| EUR_USD, one year | scored, too few | only 2 outcomes do not overlap |
| Named demo case with a yearly position | pending on purpose | shows how an outcome that is not yet known is presented |
| Paper trading on OANDA Practice | pending | 18 forecasts were issued on live prices on 2026-12-22 at 21:30 (three pairs, three horizons, model and no change). They mature between 2026-12-23 00:00 and 21:30 and are scored only when the bot runs again. No monthly or yearly paper forecast exists yet |

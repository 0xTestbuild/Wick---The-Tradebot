# Handover

State on 2026-12-22. The software was built in a separate Claude session and moved here.

## Done

- The application, its tests, the offline demo and the dashboard. What was checked and how: [VERIFICATION.md](VERIFICATION.md).
- Two studies on genuine prices from 2023 to 2025: [BTC/USDT](HISTORICAL_RESULTS.md) and [EUR_USD](HISTORICAL_RESULTS_EURUSD.md).
- Shadow mode: live prices, simulated account, no order can be sent. Tested offline, and connected to live Binance prices on 2026-12-22 without a trade.
- Control page (`console`): pause, approve or decline, close, stop. Separate from the Streamlit dashboard, which stays read only.
- OANDA Practice: connection, one cancelled order, one purchase and its sale, and two runs of the bot. The second covered the decision time of 2026-12-22: three reviews, no trade, $30.00 still in cash.
- OANDA Practice runs use $1,000 for each currency pair by default, in a ledger of their own (`paper-oanda-1000`). Tested against simulated servers only.
- Hourly bot for OANDA Practice (`hourly`), $1,000 for each of seven pairs, an activity test with a rule that lost money in its test. Code: `src/horizonlab/adapters/hourly.py`, rule: `wick/companion/wick_companion/active.py`.
- Live watcher (`watch.command`, `src/horizonlab/watch.py`): a read only local page with the hourly bot's trades and prices, about once a second.
- Wick: the companion app, the robot program and the virtual robot are in [wick/](../wick/README.md), the shells in [hardware/](../hardware/README.md). What was checked: [wick/docs/CHECKS.md](../wick/docs/CHECKS.md). No robot has been built, and no real broker is connected to the app.
- Licence chosen by the owner on 2026-12-22: GPL-3.0 for the software, CC BY-NC-SA 4.0 for the robot designs.

## Open

| Point | What is needed |
| --- | --- |
| An order the bot sends itself, on a broker's demo account | More runs that cover 16:30 New York, on days when a signal passes the rules. The settings are not loosened to force one. Never run two bots on the same account at the same time |
| The $1,000 run of the daily rules on OANDA Practice | Not started. The hourly bot (`hourly`) uses the account since 2026-12-22, by the owner's wish for frequent trades. Its positions must be closed before the daily rules can use the account |
| SPY history and study, Alpaca orders | An Alpaca paper key |
| Binance testnet orders | A testnet key and a location that Binance allows. The cloud session was refused with HTTP 451 |
| Shadow mode on real prices | The daily decision on live Binance prices was seen on 2026-12-22 at 23:30 UTC. All three coins had a signal, but with $10 each the order was below the exchange's minimum. `console binance` now gives each coin $1,000. A trade on live prices has not been seen yet: let it run across 23:30 UTC. OANDA and Alpaca prices need their own keys |
| Control page on a real practice account | Only tested against a simulated OANDA server. Start `console oanda --paper` where the practice key is stored |
| Hurst exponent | Not included, no out of sample comparison was made |
| US regulatory fees | Compare the dated entries in `costs.py` with the official notices before an SPY study |
| Windows, macOS, browsers other than Chromium | Not tested |

## Not in this repository, and how to get it back

| What | How |
| --- | --- |
| Demo database | `bash run_demo.sh` builds it again, identical, in about a minute |
| Binance prices | `python -m horizonlab fetch-history`. The licence does not allow including them |
| OANDA prices | `python -m horizonlab fetch-history --venue oanda` with a practice token. They may not be passed on |
| Study databases for the dashboard | `study develop`, then `study evaluate`. This counts as another look at the final period and is logged, although the same code and data give the same numbers |
| Records of the paper account | They stay with the session that ran the bot. A new place starts with a new, empty ledger |
| Broker keys | Never stored here. On a computer: `.env`. In a Claude cloud environment: a network secret for the broker's host |

A network secret is added by the proxy, so the program needs only placeholders: `OANDA_PRACTICE_TOKEN=proxy-injected` and the practice account number in `OANDA_PRACTICE_ACCOUNT_ID`.

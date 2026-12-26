# Wick - The Tradebot

**Wick is a trading bot that sits on your desk.** Six small USB robots, each with its own character and trading rule for currencies, coins, US shares or index funds. Plug one in, open the free app, and it recommends trades or makes them for you within your limits. [See all six in the Wick store](https://wicktradebot.myshopify.com) or [download the free app](https://github.com/0xTestbuild/Wick---The-Tradebot/releases/latest) for Windows, macOS and Linux.

## Nightveil, the first one on sale

<img src="hardware/docs/img/nightveil_front.jpg" alt="Concept art of Nightveil, a hooded ninja robot leaning on a small screen with a Pause key" width="360">

*Concept art: a computer render of the CAD parts, not a photo. The amount on the screen is made up.*

Nightveil is a small ninja for your desk, 139 x 118 x 168 mm. It watches four currencies, waits for a sharp dip inside a long climb, and shows the trade on its own screen. It starts on practice money. You can approve every trade with the dial and stop new ones with the Pause key.

- **Buy it:** as a parts kit to solder, or built and ready to plug in. Made to order, none shipped yet, sold in the US only: [Nightveil in the Wick store](https://wicktradebot.myshopify.com/products/wick-nightveil)
- **Make it:** the shells, print guide and parts are in [hardware/](hardware/README.md), and the wiring with its shopping list is in [wick/docs/HARDWARE.md](wick/docs/HARDWARE.md). The board is an Adafruit Feather RP2040 and the robot's program runs on CircuitPython
- **Licences:** the software is open source under GPL-3.0. The robot designs are shared under CC BY-NC-SA 4.0 for personal use and are not open source, see [Licence](#licence)

Trading can lose you money. Nightveil's rule lost a little in our tests, so start with practice money.

<sub>FCC notice: this device is subject to FCC rules, and delivery depends on successful completion of the FCC equipment authorization process. FCC rules do not address consumer protection, contract or other provisions of federal or state law. If authorization is not completed, we refund you in full.</sub>

## What is in this repository

This repository holds the Wick app and robot program in [wick/](wick/README.md), the shells in [hardware/](hardware/README.md), and Horizon Lab, the research software described on the rest of this page. Horizon Lab is a trading research platform and paper trading dashboard that answers two questions in dollars:

1. What happens to a $10 test allocation when a bot may choose a daily trade, a monthly position, a yearly position or cash?
2. Does it help to extend a trade automatically when it is losing after fees?

It runs offline on invented prices, replays genuine history, trades on a broker's sandbox, or follows live prices with a simulated account (shadow mode). **Horizon Lab cannot trade real money.** Live trading is disabled in its code. The Wick app is a separate program, see [below](#wick-the-desk-robot).

## Start

You need Python 3.12 or newer on Linux or macOS.

```bash
bash run_demo.sh
```

The first start downloads the pinned packages into `.venv` (needs internet) and builds the demo in about a minute. After that it runs without internet, accounts or keys. Open <http://localhost:8501>. Stop with Ctrl+C.

On Windows, create a virtual environment, run `pip install --require-hashes -r requirements.txt`, set `PYTHONPATH=src`, then run `python -m horizonlab demo`. This path has not been tested.

## Wick, the desk robot

[wick/](wick/README.md) holds the robot program, the companion for the computer, a virtual robot to try in the browser, and the wiring and parts list. The app starts on practice money. If you turn it on, it can use real money for currencies through your own OANDA account and for coins through your own Binance.US or Binance.com account. US shares and index funds use practice money for now. No real order has been confirmed with it yet. [hardware/](hardware/README.md) holds the shells to print.

The companion app and the control page (`horizonlab console`, below) are two programs with two sets of rules. The app runs the six robots' bots on daily prices. The control page steers the bot of the studies. Both use the same words (BUY NOW, HOLD, SELL, WAIT, PAUSE) and the same three levels (Safe, Balanced, Aggressive).

## What was found

**On genuine BTC/USDT prices from 2023 to 2025, buying once and holding did better than the bot, and extensions made no difference.**

| Started with | Cash | Buy and hold | Bot, always sells on schedule | Bot, automatic extensions |
| --- | ---: | ---: | ---: | ---: |
| $10 | $10.00 | $51.88 | $23.25 | $23.25 |
| $1,000 | $1,000.00 | $5,234.40 | $1,484.56 | $1,484.56 |

- The bot's largest fall was smaller: 19% against 32% for buy and hold.
- The $10 bot made one trade in three years, held from June 2023 to June 2024. A 15% fall in August 2023 stopped all new entries. Only a person can lift that halt, and the replay never does.
- The automatic policy never found an extension worth making. Only the research variants without the cost gate and the drawdown halt met any losing trade that qualified. Extending both of them there lost another $1.86 on a $1,000 base.
- The forecast model did not measurably beat the assumption that prices stay unchanged.
- This is one asset in one period that mostly rose. It is weak evidence and no prediction.

The first version of this study had two accounting errors. They were fixed and it was run again with the same settings, so 2023 to 2025 has been looked at twice for BTC/USDT. Details, all variants and all tried parameters: [docs/HISTORICAL_RESULTS.md](docs/HISTORICAL_RESULTS.md).

**On genuine EUR/USD prices of the same years, no approach was clearly better than holding cash.** This study has its own frozen settings and looked at the final period once.

| Started with | Cash | Buy and hold | Bot, always sells on schedule | Bot, automatic extensions |
| --- | ---: | ---: | ---: | ---: |
| $10 | $10.00 | $10.08 | $10.10 | $10.10 |
| $1,000 | $1,000.00 | $1,008.59 | $1,011.29 | $1,011.29 |

- The bot made one trade in three years. Its gain is too small to tell from chance.
- Which of the two is ahead depends on an assumption: holding euros is charged 3% a year here. At the 2.26% that OANDA quoted on 2026-12-22, buy and hold would have ended near $10.30.
- Without the rule that a trade must first expect to cover its costs, the bot made 38 trades and ended with $9.11.
- No extension was approved. Details: [docs/HISTORICAL_RESULTS_EURUSD.md](docs/HISTORICAL_RESULTS_EURUSD.md).

SPY is **unverified**: its history needs an Alpaca paper key.

The demo shows different numbers. Its prices are invented and say nothing about real trading.

## Dashboard

![Overview page of the demo](docs/dashboard.png)

| View | Answers |
| --- | --- |
| Overview | What happened to my money? Would something simpler have done better? What happens next? |
| Daily, monthly, yearly | Results by market and holding plan: click an amount to see its trades. Filters, deadlines and skipped opportunities |
| Trade details | Why was it opened, why is it still held, what would close it, what did it cost? |
| Extension review | Sell or wait: what was expected then and what happened later |
| Forecasts | What was predicted, what came true, and where the portfolio could be next |
| Performance and costs | Bot against cash, buy and hold and other policies; every cost |
| Calendar and operations | Coming dates, alerts, price age, ledger checks |

Each sentence is marked as recorded, estimate, hypothetical or pending and links to its record. **Look back in time** shows any earlier day as it was known then. Times are shown for Santo Domingo; set `DISPLAY_TIMEZONE` to change that. The dashboard opens the database read only, receives no keys and contains no order code.

Five named cases are in the run list of the offline demo: a right forecast that still lost money, an extension that helped, one that hurt, one that was refused, and a yearly position whose forecast is still pending.

## Commands

Run these in the project folder after the first start, or after `bash setup.sh`, which only installs.

Print the named cases:

```bash
.venv/bin/python -m horizonlab scenarios
```

Open the dashboard only:

```bash
.venv/bin/python -m horizonlab dashboard
```

Replay a configuration without a dashboard. Results go to `var/my_offline.sqlite` and appear under Records:

```bash
.venv/bin/python -m horizonlab replay --config config/example_three_markets.toml
```

Compare all extension policies, cash and buy and hold on the same data:

```bash
.venv/bin/python -m horizonlab policy-compare --config config/example_per_instrument.toml
```

Write a report or the CSV tables:

```bash
.venv/bin/python -m horizonlab report --kind monthly --out report.md
```

```bash
.venv/bin/python -m horizonlab export --out exports
```

Write one run as a JSON file for a private web page. It refuses a file that seems to hold an account number or a token. For OANDA records keep the file and the page private, because its prices may not be passed on:

```bash
.venv/bin/python -m horizonlab webdata --db var/paper.sqlite --out var/run.json
```

Recalculate every stored ledger and list contradictions:

```bash
.venv/bin/python -m horizonlab audit
```

Run the tests:

```bash
bash run_tests.sh
```

### Genuine history

Download the free Binance archive (about 100 small files), then replay it:

```bash
.venv/bin/python -m horizonlab fetch-history --venue binance
```

```bash
.venv/bin/python -m horizonlab replay --config config/example_scaled_btc_genuine.toml --start 2023-01-01 --end 2025-12-31
```

Repeat the frozen study. Both steps take a few minutes on four cores:

```bash
.venv/bin/python -m horizonlab study develop
```

```bash
.venv/bin/python -m horizonlab study evaluate
```

`study evaluate` refuses to run when the data differ from `config/study_manifest.json` or that file was edited. It records the code version and every look at the final period in `var/study/evaluation_access_log.jsonl`; the logs of the shipped results are in `config/`.

EUR_USD and SPY have studies of their own, so the frozen BTC/USDT study never changes. With an OANDA practice token:

```bash
.venv/bin/python -m horizonlab fetch-history --venue oanda
```

```bash
.venv/bin/python -m horizonlab study develop --symbol EUR_USD
```

```bash
.venv/bin/python -m horizonlab study evaluate --symbol EUR_USD
```

For SPY, use `--venue alpaca` and `--symbol SPY`, and run `study freeze --symbol SPY` once between the two study steps.

### Paper trading

Copy `.env.example` to `.env` and fill in the sandbox keys. Use accounts that nothing else uses. On **OANDA Practice**, connection, orders and a short run were checked on 2026-12-22. **Alpaca and Binance** orders have not been tested on a real sandbox, only against simulated servers, because no keys were available. Always start with the read only check:

```bash
.venv/bin/python -m horizonlab paper alpaca --check
```

Then place and cancel one small sandbox order, buy and sell back, and record every state the venue reports:

```bash
.venv/bin/python -m horizonlab paper alpaca --order-check
```

Run the bot for a limited time and number of entries:

```bash
.venv/bin/python -m horizonlab paper alpaca --minutes 60 --max-orders 5
```

```bash
.venv/bin/python -m horizonlab paper binance --minutes 60 --max-orders 5
```

```bash
.venv/bin/python -m horizonlab paper oanda --minutes 60 --max-orders 5
```

On OANDA each currency pair may use **$1,000** of sandbox money ($3,000 for the three pairs), on Alpaca and Binance $10. `--budget` sets another amount. The amount belongs to a run and never changes: the $1,000 run has its own ledger, `paper-oanda-1000`, and the earlier $10 run stays `paper-oanda` (continue it with `--budget 10`). One account serves one of them at a time.

**Protective stops and planned exits work only while this process runs.** Entries happen only at the daily review time, so a run must cover it: 15:30 New York for SPY, 16:30 New York for currencies, 23:30 UTC for crypto.

After a loss halt or an unexplained account change, look at the account, then release it. Your name and reason are recorded. On OANDA this acts on the $1,000 run; add `--run-id paper-oanda` for the $10 run:

```bash
.venv/bin/python -m horizonlab reset-drawdown alpaca SPY --operator "your name" --why "reason"
```

```bash
.venv/bin/python -m horizonlab clear-review alpaca RECONCILIATION_MISMATCH --operator "your name" --why "reason"
```

`python -m horizonlab live alpaca` lists why live trading is refused.

### Hourly bot on the practice account

An activity test with demo money, asked for by the owner because the main rules trade rarely. **The rule lost money in its test**: about 980 trades a year over seven currency pairs, and 3.1% a year lost after the gap between bid and ask, 2006 to 2014, before overnight interest ([numbers](wick/research/active_choice.json), entry `rsi2 1h up`).

```bash
.venv/bin/python -m horizonlab hourly --check
```

Without `--check` one start does one pass: it sells what has recovered, buys dips, and ends. Start it once an hour, within 25 minutes after the full hour. Each of the seven pairs has $1,000. A purchase carries its stop to OANDA, so the stop works while nothing runs here. The limits of 5% a day and 15% from the highest value stop new purchases, for each pair and for all together. It refuses to buy while the account holds anything it did not create, so do not run `paper oanda` or `console oanda --paper` on the same account.

### Shadow mode

The same bot on live prices, with an account that exists only in this program. No order is sent to anyone, so its fills are simulated and prove nothing about a broker. Binance prices need no key:

```bash
.venv/bin/python -m horizonlab shadow binance --check
```

```bash
.venv/bin/python -m horizonlab shadow binance --minutes 60
```

`shadow oanda` and `shadow alpaca` read prices with their own entries in `.env` (`OANDA_SHADOW_...`, `ALPACA_SHADOW_...`). They never use the paper keys on their own. The connection refuses every request that is not a read.

A later start continues the same run. As in paper trading, the process must run at the daily review time, and stops are watched only while it runs. Results appear in the dashboard as **Shadow run**. For `reset-drawdown` and `clear-review` on a shadow run, add `--shadow`. Fill rules: [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md).

### Control page

See the bot live in the browser and steer it. It prints a link that holds a password, opens only on this computer (`--lan` adds the devices in your network) and stops with the bot. Try it on invented prices first:

```bash
.venv/bin/python -m horizonlab console
```

Live crypto prices with simulated money, $1,000 for each coin, no key needed. `--budget` sets another amount and starts a run of its own:

```bash
.venv/bin/python -m horizonlab console binance
```

Your OANDA practice account, with its entries in `.env` and $1,000 for each currency pair, the same run as `paper oanda`. `--budget` changes the amount and starts a run of its own. Run only one bot on an account at a time:

```bash
.venv/bin/python -m horizonlab console oanda --paper
```

- **Trade for me** is the default: the bot buys and sells by itself with demo money, inside its limits, and asks nothing. Your choice stays after a reload and a restart. With **Ask me first** a new trade waits as a preview with quantity, price limit, costs, planned exit and stop. Hold the button to approve exactly that preview. It stays open for up to an hour. If the price or the size moved too far, nothing is sent.
- The page has two tabs. **Practice** holds everything below. **Live account** is switched off and says what is missing. Under Practice, a side menu leads to Overview, Market, Trades, Risk, Settings, Connections and Help.
- **The bot's bottom line** stands first on Overview, one word for each market with the reason: BUY NOW (every check passed), HOLD (the position is open and no exit rule applies), SELL (the position is being closed), WAIT (no trade passed the last daily check) or PAUSE (you paused, a loss stop is active or the price is too old). It repeats what the rules decided and promises no gain. "How sure" counts the bot's own closed trades in this run and never says more than Medium.
- **Market** shows genuine prices with their source: crypto live from Binance's public data, currencies as the daily reference rates of the European Central Bank. They are for looking only, are not stored and need no key. The bot's own prices stand below them.
- **Trading style** can only tighten the bot's fixed limits. Balanced is the default.

| Style | Size of a new trade | No new trades after a daily loss of | or a fall from the peak of |
| --- | --- | --- | --- |
| Safe | 25% of the bot's size | 2% | 6% |
| Balanced | 50% | 3% | 10% |
| Aggressive | 100% | 5% | 15% |

  If a smaller size would be below the smallest order the market takes, that smallest order is used. With $10 for each instrument this is common for crypto.
- **Pause new entries** also cancels waiting entries. Stops and planned exits keep working. The pause survives a restart.
- **Close** and **Close all positions** sell through the bot's normal exit. **Stop the bot** ends the program, and then nobody watches the stops kept in this program.
- **Hide amounts** is for streaming and also locks approvals.
- The buttons cannot raise a limit, and live money is refused. Each press is recorded in the ledger and counts once.

The Streamlit dashboard stays read only and cannot send anything.

### Optional wording by a language model

The text is complete without one. To see a reworded version beside the original, install `requirements-llm.txt`, set `LLM_PROVIDER`, `LLM_MODEL` and the provider's key in `.env`, and add `--reword` to `report`. The finished sentences of that report, amounts included, are sent to the provider. The model has no access to keys, forecasts, risk limits or orders. If it fails or changes a number, the original stays.

## Your own configuration

Copy a file from `config/`. `profile` is `per_instrument_10` ($10 for each instrument) or `three_markets_30` ($10 for each market, shared). `multiplier = "100"` scales both the money and the limit for research. Unknown keys are rejected.

## How it is built

| Part | Files in `src/horizonlab` |
| --- | --- |
| Calendars, holding plans | `calendars.py`, `horizons.py` |
| Signals, forecasts, extension rule | `strategies.py`, `forecasting.py`, `extension.py` |
| Money, risk, orders | `ledger.py`, `risk.py`, `orders.py`, `costs.py` |
| Decision engine, shared by replay, paper and shadow | `engine.py` |
| Simulated broker, replay, demo | `simbroker.py`, `runner.py`, `demo.py`, `scenarios.py` |
| Broker connections, paper and shadow runner, live gate | `adapters/` |
| Study and metrics | `research/` |
| Text, reports, exports | `reporting/` |
| Dashboard | `dashboard/` |

One SQLite file per mode in `var/`. Journal, decisions, forecasts and fills are append only; the database itself refuses changes. Back up a database in use with `python -m horizonlab backup --mode paper --to copy.sqlite`.

## More

- [docs/VERIFICATION.md](docs/VERIFICATION.md): what was checked, what was not, and why
- [docs/STRATEGIES.md](docs/STRATEGIES.md): rules for trades, forecasts, extensions and limits
- [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md): costs, data and limits of paper accounts
- [docs/METRICS.md](docs/METRICS.md): formulas
- [docs/SAMPLE_REPORT.md](docs/SAMPLE_REPORT.md): a monthly report from the demo
- [docs/HANDOVER.md](docs/HANDOVER.md): current state, open points and what is not in this repository
- [docs/SPECIFICATION.txt](docs/SPECIFICATION.txt): the original assignment

## Licence

- **Software: open source, [GPL-3.0](LICENSE).** Everything outside `hardware/`. You may use, change and pass it on, also for money, if you pass on the source code under the same licence.
- **Robot designs: [CC BY-NC-SA 4.0](hardware/LICENSE).** Everything in `hardware/`, including the programs that draw the shells, the print files and the pictures. You may print and change them for yourself and share them with credit under the same licence. Selling them, or robots printed from them, needs permission from the owner of this repository. This is not an open source licence, so please don't call the robots open source.
- Work of others keeps its own terms: see [the credits](wick/README.md#credits). Price data is not included and has its own terms.

This is research software, not financial advice.

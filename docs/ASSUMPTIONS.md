# Cost, data and operating assumptions

No broker account was available when this was built. The numbers below were recorded from public documentation and general knowledge and are marked `verified = false` in every replay. A paper run replaces them with what the venue reports for the account.

On 2026-12-22 the price step, size step and smallest order of the three crypto pairs were compared with Binance's public production rules and were equal. The SPY numbers were not checked against a venue.

The currency numbers were compared with an OANDA practice account on the same day. Smallest order and price precision agree. Average half spread of EUR_USD in OANDA's candles from 2016 to 2022: 0.71 bp, against 0.7 bp assumed; between 17:00 and 18:00 New York it is more than twice as high, but no planned entry or exit falls there; a stop can. Financing and one margin differ. They were left as they were, because the study was frozen:

| | Assumed in replays | OANDA on 2026-12-22 |
| --- | --- | --- |
| Holding EUR_USD, bought / sold, a year | -3.00% / +0.50% | -2.26% / +0.23% |
| Holding USD_JPY, bought / sold, a year | +2.00% / -5.50% | +1.86% / -3.89% |
| Holding GBP_USD, bought / sold, a year | -1.20% / -1.20% | -1.24% / -0.81% |
| Margin of USD_JPY | 2% | 5% (no effect here: the full size must fit the $10) |

Paper runs read the rules from the account and do not use these assumptions.

## Costs in replays

| Instrument | Fee | Half spread | Slippage per fill | Smallest order | Settlement |
| --- | --- | --- | --- | --- | --- |
| SPY | none to buy; regulatory fees on sales, rounded up to one cent | 0.5 bp | 1 bp | $1, fractions to 0.000001 | 1 to 3 business days by date |
| BTC/USDT | 0.10% in the asset received | 0.5 bp | 2 bp | 5 USDT, step 0.00001 | immediate |
| ETH/USDT | 0.10% | 0.5 bp | 2 bp | 5 USDT, step 0.0001 | immediate |
| SOL/USDT | 0.10% | 1 bp | 3 bp | 5 USDT, step 0.001 | immediate |
| EUR_USD | in the spread | 0.7 bp | 0.3 bp | 1 unit | none, margin 2% |
| USD_JPY | in the spread | 0.6 bp | 0.3 bp | 1 unit | none, margin 2% |
| GBP_USD | in the spread | 0.8 bp | 0.3 bp | 1 unit | none, margin 5% |

- One basis point (bp) is 0.01%. The study repeats its main runs with zero, double and triple costs and with fills one bar later.
- Overnight financing for currencies is a fixed yearly rate per side. Real rates change daily, so currency results over months are approximate.
- Regulatory fee rates (SEC, FINRA TAF) are dated entries in `costs.py`, written from memory and not complete. Check them against the official notices before a genuine SPY study. At $10 the rounding to one cent matters more than the rate. Alpaca describes the fees at <https://docs.alpaca.markets/docs/regulatory-fees>. The CAT fee is not modelled.
- Taxes, data subscriptions and withdrawal fees are not included. Idle cash earns nothing.

At $10 the venue minimum matters: a BTC or SOL sale below 5 USDT is impossible, so fees or a partial exit can leave a remainder. It stays in the ledger, is shown, counts as zero in "if sold now", and is sold with the next sale of the same instrument and allocation.

## Fills in replays

- Decisions use completed bars. A market order fills at the next bar's open, at the bid or ask, plus slippage.
- A resting stop fills at the worse of its trigger and the bar's open. If one bar touches stop and target, the stop comes first.
- Volume limits and market impact are not modelled. This is harmless at $10 and optimistic at large multiples.
- The spread is simulated, also for currencies, where OANDA's candles contain the real one.

## Money

- Crypto uses USDT. The conversion from USD is recorded as its own movement at 1.00 with no cost by default (`usd_usdt_rate`, `usd_usdt_cost`). USDT can trade away from one dollar.
- The $10 limit applies when a position is opened, including open orders and fee reserves. A position that grows past $10 stays, further buying is blocked and an alert says so.
- Nothing is borrowed for spot trades. A currency position uses margin accounting, but its full dollar size must fit the $10.
- Paper runs on OANDA Practice use $1,000 for each currency pair since 2026-12-22. The owner asked for $1,000 in each market, read here as each pair. A $100 default was replaced the same day, before any run used it. That is the $10 profile multiplied by one hundred, for the money and the limit alike. The studies, the demo, shadow mode and the other sandboxes keep their amounts.
- The two $10 profiles and the scaled runs are separate experiments with separate ledgers. They are never added together.

## Genuine data

| Source | Use | Status here |
| --- | --- | --- |
| Binance public archive, spot 30 minute candles | BTC/USDT study | downloaded, 99.75% of expected bars, 85 off grid bars excluded, missing bars left missing |
| Alpaca stock bars | SPY study | **UNVERIFIED**, needs a paper key and network access |
| OANDA candles | EUR_USD study | downloaded, 99.86% of expected bars, missing bars left missing |

The Binance archive is licensed CC BY-NC-SA 4.0 for personal and research use (<https://github.com/binance/binance-public-data>). It is not part of this package. The manifest stores its fingerprint, and `fetch-history` downloads it again.

SPY signals use dividend and split adjusted prices; fills, dividends and splits use raw prices. Only regular session bars count. BTC, SPY and the main currency pairs are known today to have survived and grown, so choosing them benefits from hindsight.

## Paper accounts

- **Protective stops and targets work only while the paper process runs.** They are watched by the program, not placed at the broker.
- Alpaca Paper does not charge regulatory fees and does not simulate dividends (<https://docs.alpaca.markets/us/docs/paper-trading.md>), so its results look slightly better than a real account's.
- The Binance testnet refuses some locations (HTTP 451), including the one where this was built. It has its own thin order book and is reset from time to time. Signals use public production candles; fills come from the testnet.
- Use an account that nothing else uses. Unknown positions stop a start; unknown activity later blocks entries until `clear-review`. Orders the bot did not create are never cancelled or sold.

## Shadow mode

Live prices with a simulated account. Decisions, risk limits and bookkeeping are the same code as in paper mode, with the same default settings. These points are assumptions, not observations:

- **Fills.** An order fills in full at the first live quote requested after it, normally about 20 seconds later, at the bid or ask plus the slippage in the table above. An entry does not fill beyond its price limit or after its entry window. Nothing fills in a closed market or at a quote older than two minutes. Partial fills, queues, refusals by a broker and market impact are not simulated, so results can look better than a real account's.
- **Costs.** The spread is the live one. Binance's price and size rules are read from production, its 0.1% fee is assumed. Alpaca and OANDA rules come from the account behind the key.
- **Overnight financing** of currencies uses the venue's current rate at each 17:00 New York close, three days on Wednesdays, at the latest price seen. After a pause, closes that were missed are booked at the price of the restart.
- **Dividends** are credited on the ex-date, although a broker pays later. Share splits change the simulated holding.
- **Prices.** Binance: public production prices. OANDA: prices of the practice server. Alpaca: the free IEX feed unless `ALPACA_DATA_FEED` says otherwise.
- **Isolation.** Own database (`shadow.sqlite`), price cache (`shadow_data`) and keys. The connection refuses every request other than GET, and the runner refuses an account that could take orders.
- Stops, targets and entry expiry work only while the process runs. After a restart the simulated account is rebuilt from the append only records.

## Live trading

Disabled for every venue in code. The command `live` lists all missing conditions and sends nothing. Enabling a venue would be a reviewed code change.

## Language model

Off by default. If configured, `report --reword` sends the finished sentences of one report, which include amounts and dates, to the chosen provider. A new wording is rejected if any number, date, symbol, link or word such as "estimated" changes. The original is always shown as well. The model cannot see credentials and has no way to trade.

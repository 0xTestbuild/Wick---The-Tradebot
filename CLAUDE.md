# Wick - The Tradebot

Python package `horizonlab` (in `src/`): trading research platform and paper trading dashboard. Read `docs/HANDOVER.md` first for the current state. The full assignment is `docs/SPECIFICATION.txt`.

## Commands

- `bash setup.sh`: install pinned packages into `.venv`
- `bash run_tests.sh`: all tests, about 30 seconds. Offline
- `bash run_demo.sh`: build the offline demo and open the dashboard on port 8501
- `.venv/bin/python -m horizonlab audit`: check the ledger of the demo; `--db var/paper.sqlite` for the paper records
- `.venv/bin/python -m horizonlab shadow binance --minutes 60`: live prices, simulated account, no order can be sent. Records in `var/shadow.sqlite`
- `.venv/bin/python -m horizonlab console`: control page on port 8601 with invented prices; `console binance` for live prices with simulated money, `console oanda --paper` for the practice account
- `.venv/bin/python -m horizonlab --help`: everything else; examples are in `README.md`
- `.venv/bin/python -m horizonlab hourly`: one pass of the hourly bot on the OANDA practice account, `--check` sends nothing. Only one bot per account, and one thread runs it: see the project memory
- `.venv/bin/wick`: the companion app, real prices and pretend money
- `wick/phone`: the same program as an Android and iPhone app, see `wick/phone/README.md`. A change in `wick/companion` changes the phone apps too
- `bash wick/run_tests.sh`: tests of the Wick robot program and companion, about 45 seconds. Needs `pip install -e "wick/companion[virtual]"` and one run of `wick/tools/build_firmware.py`. Start with `wick/README.md`

## Rules from the owner's assignment

- Offline or paper only. Never place a live order, ask for real money or require live credentials. Live paths are tested with mocks.
- The owner decided on 2026-12-23 that buyers can trade real money in the Wick companion, in their own exchange account and by their own hand. Claude still never places such an order and never handles the key.
- Never report a mock, a simulated fill, a missing key or an expired demo account as a successful broker check. Say UNVERIFIED.
- Never pick a favourable period and never replace missing history with invented data.
- An explanation may use only what the ledger or the strategy recorded.
- The dashboard only reads and can never send an order. A language model gets no access to keys, forecasts, risk limits or orders.
- Never ask for a key in the chat. Never commit `.env`, `var/`, downloaded prices or account numbers.

## The studies are frozen

- `config/study_manifest*.json` hold the frozen settings. Two tests compare them with the code fingerprint `b6f20a8b35723e19`. They fail when a file that `code_fingerprint` in `src/horizonlab/runner.py` covers changes. This is intended: such a change means the published results no longer describe the code and needs a new study version, stated openly in `docs/HISTORICAL_RESULTS*.md`.
- Do not evaluate 2023 to 2025 again to try out settings. BTC/USDT was evaluated twice, EUR_USD once. Every evaluation is logged.
- `docs/VERIFICATION.md` states what was really checked, with time and evidence. Keep it true after each change.

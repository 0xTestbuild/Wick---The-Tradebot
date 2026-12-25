# Wick: robot program and companion

Wick is a small desk robot with a screen, a dial, a Pause key and lights. It shows what a trading program on your computer wants to do, and a held dial approves one exact order.

**It starts with pretend money.** Each bot connects to your own account at the platform for its market: OANDA for currencies, Binance.US or Binance.com for coins. Currencies and coins can use real money, after a first small trade that you make yourself.

**In version 1.6.1 some prices are missing.** Alpaca wants 30 days' written notice before an app that uses its service is offered to others, so the app no longer uses Alpaca. Working: Nightveil, Tux Terminal's coins, and Shiftforge's currencies with an OANDA account. Waiting, shown as "Prices coming back soon": US shares and index funds (Shiftforge, Raster, Tux Terminal), and Keycap Cat and Vault Drake, because no source was found yet whose terms allow a public app and that has coin prices for every four hours. Open trades of a waiting bot keep their stops and can be sold at any time.

No real order has been made with it by us: UNVERIFIED until a person has done that first trade. No robot has been built yet. Everything here was tested on a virtual robot that runs the same robot program. What was checked, and what still needs real parts, is in [docs/CHECKS.md](docs/CHECKS.md).

## The companion app

```bash
python3 -m venv .venv                              # skip this line if setup.sh has made it
.venv/bin/pip install -e wick/companion
.venv/bin/wick
```

It opens a window in your browser that only this computer can reach. The robot is optional.

- **Practice** tab: a pretend account for each of the six bots, on real market prices. You choose for each bot, on the first page. **Ask me first**: it recommends a trade, and you approve it by holding a button or the robot's dial. **Trade for me**: it buys by itself within your limits. The choice is remembered and goes on by itself after each start until you press Pause. One bot is on duty at a time. If the bot has no idea, you can buy your own pick under the same limits.
- **Live account** tab: connect your own account at OANDA, Binance.US or Binance.com, make one small real trade, set your limits, and choose Trade for me or Ask me first. Or rehearse on a simulated broker. See [docs/LIVE_USE.md](docs/LIVE_USE.md).
- **Connections**: choose the platform, enter its key, see the account. With OANDA's free practice account, practice orders really go there and stops rest there. Coins practise with live prices and Wick's own pretend money.
- **Bottom line** for each market: BUY NOW, HOLD, SELL, WAIT or PAUSE, with the reason, the costs and how sure the bot is. "How sure" counts what the same rule did on that market before: low or medium, never high.
- **Prices**, named beside each price: the European Central Bank's daily reference rates for currencies, and CoinLore's average over many exchanges for coins, new every few minutes, with the finished days of the last year. Neither has a gap between buying and selling, so practice trades add an assumed one. A connected platform brings its own live prices, and Shiftforge needs OANDA's for its currencies. Coin data provided by [CoinLore](https://www.coinlore.com/).
- **Risk**: Safe, Balanced or Aggressive. They set the loss at a stop (0.5, 1 or 2% of the account), the largest position (12.5, 25 or 50%, because each bot watches several markets), and when new trades stop (2, 3 or 5% lost in a day, or 6, 10 or 15% below the peak). A price can jump over a stop, so a loss can be larger.
- **Wick Plus**: a code from the store, 90 days with every robot. It adds the AI second opinion, more alerts, also on your phone through the free app ntfy, and a monthly report with a trade journal. The days start when you enter the code, and the app checks it without asking anybody. The rules, limits, stops, and alerts about orders and losses never need it. The second opinion comes from OG, Wick's own AI, which is **not open yet**: until then the app says so. What it gets and answers is in [ai/README.md](ai/README.md).
- **First start**: choose who trades, press Start, and the bot works with $1,000 of pretend money. "Ask me before" is the second button. Closing the page leaves Wick running; open the app again to get the page back.
- **Terms**: the first start shows the Terms of Use. Until you accept them the app opens no trade. A new version asks again. Stops and your own sales never wait for it.
- **AI check**: a small regression model learns from daily prices on your computer. If you switch it on, it can stop a bot's purchase, but it can never start or enlarge one or touch a sale. It is off at first, because it made results slightly worse in the test. Its test score over the last 250 days, for coins 100, is always shown, also when it is no better than assuming no change. It is not a language model, and OG's second opinion has no say in any trade.

Stops rest at a connected platform and work there while the app is closed. In Wick's own practice account, stops and planned exits work only while the app runs. The rules act on completed bars of a day, for Shiftforge's currencies an hour, and for Keycap Cat and Vault Drake four hours. In the 2026 test the bots made about 1 to 8 trades a week, and some weeks have none. No rule here is certain to make money, and some lost it: [docs/ACTIVITY.md](docs/ACTIVITY.md) has the tests, also the ones that failed.

To build an app without Python: `.venv/bin/pip install pyinstaller==6.22.3`, then `.venv/bin/python wick/tools/package_app.py`. The result in `wick/dist/app` fits the system it was built on and is not signed. `wick/tools/try_app.py` opens it and checks the prices.

## On a phone

The same program as an app for Android and iPhone, without a computer or a robot: [phone](phone/README.md).

## Try the robot without hardware

The virtual robot runs the real robot program. This demo uses an invented market:

```bash
.venv/bin/pip install -e "wick/companion[virtual]"
.venv/bin/python wick/tools/build_firmware.py      # downloads the pinned robot libraries once
.venv/bin/wick run --virtual
```

Open <http://127.0.0.1:7412/>. On Windows use `.venv\Scripts\` instead of `.venv/bin/`.

1. Press the dial (Space) to start the demo.
2. Hold Pause (P) for one second. Entries always start paused.
3. The screen shows ACME. Press the dial to see the exact order.
4. Hold the dial until the bar is full. The first simulated fill appears about a second later.
5. Turn to the ACME holding, press, and hold again to sell.

The result reads **PRICE UP 0.5%** and **YOU LOST $0.15**. Both are true: the asset rose by $0.05 and two fees cost $0.20.

## Use your trading program

```bash
bash setup.sh                                      # Horizon Lab's own packages
.venv/bin/pip install -e "wick/companion[virtual]"
.venv/bin/wick run --virtual --desk horizonlab
.venv/bin/python -m horizonlab dashboard --db ~/.config/wick/data/horizonlab.sqlite
.venv/bin/python -m horizonlab audit --db ~/.config/wick/data/horizonlab.sqlite
```

This replays Horizon Lab's seeded, invented market with $10 for each of three assets. Its engine, risk rules and records are unchanged. Wick only adds a gate in front of new entries. Stops, planned ends and extensions run without you. The dashboard stays read only. The records folder differs per system, and the companion prints it.

`wick app --virtual` joins the virtual robot to the app and its real prices. With a real robot, leave out `--virtual`. With `wick run`, `--auto` offers automatic entries, still simulated, after you type a phrase. It is off at every start.

## Documents

| | |
| --- | --- |
| [docs/HARDWARE.md](docs/HARDWARE.md) | wiring, pins, voltages, power, shopping list |
| [docs/SETUP.md](docs/SETUP.md) | assembly, flashing, Linux setup, first build |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | the USB messages |
| [docs/LIVE_USE.md](docs/LIVE_USE.md) | real money: how it works, and what is not checked |
| [docs/ACTIVITY.md](docs/ACTIVITY.md) | the active rules and the ones from popular open source bots: how often they trade, what they earned and cost |
| [docs/RESULTS.md](docs/RESULTS.md) | the older daily rules, used until 2026-12-22, on past prices |
| [docs/CHECKS.md](docs/CHECKS.md) | checks that were run, and bench tests still needed |

Tests: `.venv/bin/pip install pytest`, then `bash wick/run_tests.sh`.

## Licence

The software is open source under [GPL-3.0](../LICENSE). The robot shells in [hardware/](../hardware/README.md) are under [CC BY-NC-SA 4.0](../hardware/LICENSE): free to print and change for yourself, not for resale.

## Credits

Tux was drawn by Larry Ewing with The GIMP. The robot's screen uses letters of the Inter font by The Inter Project Authors, under the SIL Open Font License 1.1 ([text](firmware/fonts/OFL.txt)). The robot uses CircuitPython and Adafruit's libraries (MIT).

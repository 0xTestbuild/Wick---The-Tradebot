# What was checked

2026-12-22, Linux, Python 3.13, commit of this file. **No electronics exist yet.** "Virtual robot" means the unchanged robot program running on a computer with simulated parts.

| Check | Result | How |
| --- | --- | --- |
| $10.00 trade on all six models: "PRICE UP 0.5%", "YOU LOST $0.15", ledger $9.85 | PASSED | virtual robot |
| Extra presses and holds after an approval | PASSED, one order | virtual robot |
| Cable pulled after submission, fill arrives meanwhile, reconnect | PASSED, one order, entries stay paused | virtual robot |
| Pending, partial, filled, rejected and stale screens differ in words | PASSED, also looked at | virtual robot |
| Streaming mode shows no money and accepts no approval | PASSED | virtual robot |
| Dial cable pulled | PASSED, pauses and says so | virtual robot |
| Lost reply, lost request, restart, price change, expired or altered preview | PASSED, never a second order | companion with simulated broker |
| Protective stop works while paused and without a robot | PASSED | companion with simulated broker |
| Horizon Lab with every entry approved gives the same trades as Horizon Lab alone | PASSED, two replay months of invented prices | adapter |
| Horizon Lab records after use with Wick | PASSED, its audit finds no problem | adapter |
| Serial driver, and silence before a valid hello | PASSED | Linux pseudo terminal |
| Home screen: open profit or loss, SIM and the state in words | PASSED, also looked at on all six models | virtual robot |
| Lights stay under 120 mA in every state, model and level | PASSED | calculation |
| Robot program compiles for CircuitPython 11.0.1 | PASSED | mpy-cross 11.0.1 |
| Horizon Lab's own tests, with the study fingerprint | PASSED | `bash run_tests.sh` |

## The app

| Check | Result | How |
| --- | --- | --- |
| Risk levels, limits, stops, planned ends, daily and peak loss stops | PASSED | `test_app.py`, invented prices |
| Bottom line repeats the rules, the limits and, when switched on, the AI check | PASSED | `test_app.py`, and looked at on the virtual robot |
| "How sure" counts the same rule as the bot, on earlier days only | PASSED | `test_app.py` |
| The rules never use later prices, and the app decides the same as the tested rules | PASSED | `test_app.py`, `test_active.py`, `test_popular.py` |
| AI check never uses later prices, can only stop an entry, and does so only when switched on | PASSED | `test_app.py` |
| A broker that is not the simulated one is refused, also after activation | PASSED | `test_app.py` |
| The window refuses other sites and a missing token | PASSED | `test_app.py` |
| Trade for me and Ask me first: one press, remembered for each bot and separately for real money. Trade for me goes on by itself after a start until the owner's own pause | PASSED | `test_app.py`, `test_live.py` |
| An order that nobody answered is shown again with a fresh price | PASSED | `test_app.py` |
| Real money path: purchase, resting stop, sale, fees in coins, lost answers, crash, partial fills, coins sold elsewhere, limits, first trade | PASSED against a simulated exchange only. No real order was made | `test_live.py` |
| OANDA and Alpaca: orders, resting stops, lost answers, refusals, interest, foreign trades, two platforms for one bot | PASSED against simulated platforms only | `test_platforms.py` |
| OANDA practice account: rules, prices, balance, 2,499 finished days and hours, one finished order of another bot looked up | READ on 2026-12-23 at 04:34 UTC. Nothing was sent | by hand |
| Sign in with Alpaca, paper account: the whole way, a stolen code, late and silent answers | PASSED against a simulated Alpaca only. Switched off. With the real one UNVERIFIED: there is no id yet | `test_signin.py` |
| Refusal of a wrong key at OANDA's real address and at Alpaca paper | PASSED on 2026-12-23 at 04:34 UTC | by hand |
| The page in a browser: connect both platforms, trade, first real trade and limits, computer and phone width | PASSED with simulated platforms | by hand |
| Rules, prices and the refusal of a wrong key at the real Binance.US | PASSED on 2026-12-23 at 04:05 UTC, without an account | by hand |
| Real prices: ECB rates for four currencies, Alpaca quotes, daily and four hour prices of ten coins | READ on 2026-12-22, about 23:43 UTC | the running app |
| Every section, a practice purchase and the live rehearsal, light and dark, 1240 and 390 pixels wide | PASSED, no script errors | Chromium |
| App without Python opens, shows real prices, closes | PASSED on Linux and on GitHub's Windows and macOS machines (macOS: commit 036e878, 2026-12-22 23:06 UTC) | `try_app.py` |
| Practice run of the six robots | PASSED: real prices from Alpaca, OANDA practice and Kraken, one run at 23:28 UTC on 2026-12-22, and 60 days replayed in one step and in 97 steps with the same trades. No order goes anywhere | `python -m wick_companion.six --dir FOLDER`, `test_active.py` |

## Wick Plus, 2026-12-24

| Check | Result | How |
| --- | --- | --- |
| Codes: the seal by RFC 8032's example, damaged and foreign codes, 90 days from the entry, several codes one after the other, the end | PASSED | `test_plus.py` |
| Terms: no trade before they are accepted, also not with the robot's button, a new version asks again, sales go on | PASSED | `test_plus.py` |
| Alerts: each one once, free and Plus ones, switched off, no amounts and no words of a platform to the outside or on stream | PASSED | `test_plus.py`, invented prices |
| An alert through the real ntfy.sh and read back there | PASSED on 2026-12-24 | by hand |
| Monthly report and journal against the ledger | PASSED | `test_plus.py` |
| Second opinion: question without money or free text, invented numbers and promises refused, code as sign-in, trading goes on without an answer | PASSED with a stand-in for the AI only | `test_plus.py`, `ai/server.py` |
| All new pages, light and dark, computer and narrow | PASSED, no script errors | Chromium |

Not checked: OG itself, which does not exist yet for customers; a notification seen on a real Windows, Mac or Linux screen or on a phone; a code sent with a real order; a report over a whole real month.

## First start for a buyer, 2026-12-25

| Check | Result | How |
| --- | --- | --- |
| One choice, then the bot trades with pretend money, or asks first. Who used an earlier version is not asked again. Real money keeps its own switch | PASSED | `test_app.py` |
| From the start button to usable signals with real coin prices | PASSED: 1 to 2 seconds. Reading the history took 18 seconds before | by hand in Chromium, one computer, one connection |
| Mac app: a second click on the icon opens the page again, Quit ends it | see the workflow `wick.yml` | `try_app.py` on GitHub's Macs, with a script in place of the browser |

## Version 1.6.1, without Alpaca, 2026-12-25

| Check | Result | How |
| --- | --- | --- |
| No bot asks Alpaca for anything, also with a saved key. Shares and funds say "Prices coming back soon" | PASSED | `test_app.py` |
| Open pretend coin trades of Keycap Cat and Vault Drake after the update: kept, stop works, sale works, nothing new is bought, the rule goes on once prices are back | PASSED, invented prices | `test_app.py` |
| Real coins of a waiting bot: stop stays at the exchange, sale works | PASSED against a simulated exchange only | `test_live.py` |
| Ten coins from the real CoinLore: price with its time, 365 finished days | READ on 2026-12-25 at 21:05 UTC, first read about 15 seconds | by hand |
| Tux's two rules on CoinLore's days next to the days of the earlier source, 1,650 coin days of 2026 | The same purchase signal on 97.8% (own rule) and 99.8% (Simple) of the days. Stops are usually 10% closer, because an average over many exchanges has smaller ranges | by hand |
| First start, every page that changed, a waiting bot, computer and narrow | PASSED, no script errors | Chromium |
| With OANDA connected, a currency's rule, AI check and stop use only OANDA's own candles and prices. While those are missing it buys nothing. Before, the European Central Bank's daily rates could fill in until OANDA's days had arrived | PASSED against a simulated OANDA | `test_platforms.py` |
| Every page names its sources with a link: "Data provided by CoinLore", and for the European Central Bank which rates Wick calculates and that they are not for real trades. The order window too | PASSED on 2026-12-26 with real prices | Chromium |

The results in ACTIVITY.md were not counted again with CoinLore's prices.

## Not checked

- The app on a person's own Windows or Mac, their warnings for unsigned programs, and a real robot on either: UNVERIFIED.
- Stock prices and orders with an Alpaca key: UNVERIFIED. No key was used.
- Orders from the app at OANDA, practice or real: UNVERIFIED. Another bot uses the only practice account here, so the app has sent nothing there.
- Keys in Windows Credential Manager, macOS Keychain and Secret Service: UNVERIFIED. The tests use a stand in.
- The app running for days, through sleep and network loss: UNVERIFIED.
- The Linux rule file and `doctor --reconnect` with a real cable: UNVERIFIED.
- A real account at Binance.US or Binance.com: UNVERIFIED. No real order was sent. Binance.com could not be reached at all from here.
- Extensions with their reason on the holding card: checked with the simulator's scripted example. Horizon Lab's own extension did not occur in the replayed months.

## Bench tests before relying on a robot

1. The program starts and has memory to spare on a real Feather RP2040. The letters of the screen take about 55 KB of its 264 KB.
2. Picture position, rotation and colours of the display.
3. Dial direction, clicks per step, and press travel and force with the knob on. The shells assume 4 N, because the maker gives no value.
   Also try quick taps: the program reads the keys once per round, so a tap during a slow screen redraw could be missed.
4. Current at 5 V: idle, all lights at level 10, and brightness 10. Must stay under 330 mA.
5. Inrush at plug in, compared with the 10 uF that USB allows.
6. Light data at about 4.3 V supply, with the final cable lengths.
7. Temperature in a closed shell after two hours at full brightness.
8. 100 times unplugging and replugging on each operating system, and sleep and wake.
9. Reading the screen from 60 cm, also by a person with a red and green weakness.
10. All dimensions marked as assumptions in the shell files.

## The phone apps, 2026-12-24

On a virtual Pixel with Android 15 (`phone/android/try_app.py`, workflow `wick-phone.yml`): first start, real coin prices from the internet, trading on in the background with its notification, an alarm set for the next look while the phone was forced to sleep, and going on by itself after a stopped app and after a restart of the phone.

On a virtual iPhone SE with iOS 18.5 (`phone/ios/Tests/WickTests.swift`, same workflow, version 1.4.1, commit 36d80c0): first start, real coin prices from the internet, a last look when the app was closed, coming back to it, going on by itself after a stopped app, and the choice of platforms for real money. The build for real iPhones also succeeds, but without a signature it can't be installed. iOS never ran a planned background look in this test: when it does is up to iOS, and a virtual iPhone doesn't show it.

Found by these tests and fixed in 1.4.1: on an iPhone the program did not start at all (its folders were missing from Python's search path), and a tap did nothing when the page refreshed in that moment (4 of 30 taps in a browser, now 0 of 30).

Not checked: a real phone, a night of real sleep, a phone maker's battery saver, a filled trade on a phone, a connected account from a phone, and real money.

## Together with the rest of the repository

After merging the control page, the $100 runs and the robot shells on 2026-12-22, all 340 tests of Horizon Lab and all tests in `wick/` passed on Linux. The bottom line words and the three levels were compared by reading both programs. Three differences are intended: the control page also says SELL SHORT and BUY BACK for currencies, it shows PAUSE when the owner has paused, where the app keeps the bot's word and shows the pause beside it, and it needs 30 closed trades for "Medium", the app 20.

## Trend rules for coins, 2026-12-24

All tests in `wick/` passed on Linux with the new rules, among them: no signal uses a later price, the result does not depend on when the run is called, the stop never moves back, and an open trade ends by the rule that began it. Beside the author's own program the signals of BTC, ETH and SOL in 2022 were the same. The practice runs were tried on copies of their records first, and the first real pass at 15:03 UTC kept every result and open trade. A coin trade opened by the new rules had not been seen by then: UNVERIFIED. Results on past prices: [CRYPTOBOT.md](CRYPTOBOT.md).

## The practice edition for the App Store

2026-12-25. Not submitted, and never on a real iPhone.

| Check | Result | How |
| --- | --- | --- |
| It trades with pretend money. Connecting, signing in, real money, codes and the AI outside are refused, and it asks only CoinLore and the European Central Bank | PASSED | `test_practice_edition.py`, offline |
| Every page with live prices, one purchase, the change of the bot | PASSED, also looked at. No error in the page | by hand in Chromium in the size of an iPhone |
| Xcode 26.3 builds the full app and uses it on a virtual iPhone | PASSED | `wick-phone.yml`, commit 15e794f |
| Apple's check of an upload, with the reasons in the privacy manifest | UNVERIFIED | needs an account |

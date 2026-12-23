# Real money

Wick starts with pretend money. Real money is the owner's own step, in the app under **Live account**. Wick never holds money and nobody else gets the key.

**UNVERIFIED with a real account.** Everything below was tested against a simulated exchange that speaks the documented interface (`tests/test_live.py`). Only the public price and rule pages of Binance.US were read for real. The first real order is made by a person, in step 2.

## Three steps

1. **Connect.** Create a key at your exchange with reading and spot trading allowed and withdrawals off. Type it into the app's own window. It goes into the key store of your computer (Credential Manager, Keychain or Secret Service), never into a file, a log or a chat. The app can't see whether withdrawals are off, so check that yourself.
2. **One small real trade.** You hold a button. Wick buys the smallest amount of Bitcoin that can also be sold again (about $2 at Binance.US and $6 at Binance.com in December 2026), places a stop at the exchange, and sells again. Only when all three work does the exchange open for step 3, on this computer.
3. **Limits.** The most for one trade, for all new trades of a day, in total, and the loss in a day that stops new trades. At most $500, $1,000 and $2,000. They hold for 30 days, then you look at them again.

After that, **Trade for me** or **Ask me first**, as in practice. The choice for real money is separate from the one for practice. Trade for me goes on by itself after a restart until you press Pause.

## Which bots and where

| Exchange | For whom | Fee per order, read on 2026-12-23 | Pays in |
| --- | --- | --- | --- |
| Binance.US | US residents, [not in every state](https://support.binance.us/en/articles/9842798-list-of-supported-and-unsupported-states-and-regions) | [0.02% or less](https://www.binance.us/fees) | USD |
| Binance.com | outside the US, where it serves the country | [0.10%](https://www.binance.com/en/fee/trading) | USDT |

Vault Drake, Keycap Cat and Tux Terminal fit, Tux with its ten coins only. The other bots stay in practice: Alpaca must approve apps that trade live for others, and OANDA is not built. Kraken was left out because its starting fee of [0.80%](https://www.kraken.com/pro/fees) would cost Vault Drake more than its trades earned in the test. Another exchange is one class in `exchange.py`.

The test results in [ACTIVITY.md](ACTIVITY.md) hold here too: in 2026 Vault Drake lost 27% a year and Keycap Cat 2%.

## How an order is handled

- It is written down first and marked as sent before it leaves. After a lost answer or a crash it is looked up by its own number and never sent again.
- A purchase is a limit order for this moment, at most 0.5% above the price that was shown. What does not fill at once is dropped.
- Every open trade gets a stop that rests at the exchange and works while the computer is off. It sells down to 3% below the stop price. After a larger jump it waits, and Wick sells when it runs again.
- Other exits (the strategy, the planned date) need Wick to run. Wick lifts the stop, then sells.
- Fees are taken in coins at a purchase, so a rest smaller than the exchange's step can stay in the account. It is sold with the next sale of that coin.
- Coins that the owner sold or moved elsewhere are noticed. Wick then waits instead of selling something that is not there.
- Trades under $10 are not made, because they could not always be sold again.
- A bot that holds real positions can't be changed for another one, so nothing is left unwatched.

## Not done

- A real account: UNVERIFIED for both exchanges. Binance.com can't be reached from where this was built.
- The USB messages protect against mistakes, not against another program on the same computer. Approvals are not signed.
- No lawyer has looked at selling this in any country.

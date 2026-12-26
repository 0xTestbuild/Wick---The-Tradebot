# Your accounts and real money

**Version 1.6.1 does not use Alpaca**, and shares and funds wait for prices. What this page says about Alpaca describes code that is switched off (`OFF` in `feeds.py`). Keycap Cat and Vault Drake wait for four hour coin prices: they buy nothing, while coins that they already hold keep their stop at the exchange and can be sold.

Wick starts with pretend money. Real money is the owner's own step, in the app under **Live account**. Wick never holds money and nobody else gets the key.

**UNVERIFIED with a real account.** Everything below was tested against simulated platforms that speak the documented interfaces (`tests/test_live.py`, `tests/test_platforms.py`). For real, these were only read: the public prices and rules of Binance.US, and prices, candles, balances and one finished order of an OANDA practice account. Wick has sent no order to any platform yet. The first real order is made by a person, in step 2.

## The platforms

| Platform | Markets and bots | Practice | Real money | Cost, read on 2026-12-23 |
| --- | --- | --- | --- | --- |
| OANDA | Currencies: Nightveil, Shiftforge | yes, its free practice account | yes | No commission on a standard account. The gap between both prices, and interest for each night |
| Alpaca | US shares and funds: Shiftforge, Raster, Tux Terminal | yes, its free paper account | no, see below | No commission |
| Binance.US | Coins: Vault Drake, Keycap Cat, Tux Terminal. US residents, [not in every state](https://support.binance.us/en/articles/9842798-list-of-supported-and-unsupported-states-and-regions) | Wick's own pretend money | yes, in USD | [0.02% or less](https://www.binance.us/fees) per order |
| Binance.com | Coins, outside the US where it serves the country | Wick's own pretend money | yes, in USDT | [0.10%](https://www.binance.com/en/fee/trading) per order |

A bot with two markets uses two platforms at once with one pot of money. Shiftforge keeps its rules for shares, and trades currencies by the hourly rule of the OANDA bot (`horizonlab hourly`): a dip of the 2 hour RSI below 10, above the average of 200 hours. That rule lost about 3% a year in its test from 2006 to 2014. The app trades the four pairs that are priced in dollars, the OANDA bot seven.

- **OANDA** gives each customer a token and an [API licence](https://docs.oanda.com/9753050d-bf8b-44ea-a51a-3624e14664d1/api_license_agreement_oc.pdf) of their own (the US one of 2021 was read). It covers automated trading in the customer's own account, forbids sharing access, and says that an automated system should be supervised. It needs a [v20 account](https://developer.oanda.com/rest-live-v20/introduction/), which OANDA Global Markets and OANDA TMS do not offer, and Wick needs it in US dollars. Whether OANDA wants an agreement with the maker of an app was not answered by its pages.
- **One program per OANDA account.** All orders in a pair are one position there. Wick picks an account without open trades when you connect, and buys nothing in a pair that somebody else holds.
- **Only OANDA's own prices count.** With an OANDA account, Wick's currency rules use OANDA's candles and live prices. The daily rates of the European Central Bank are for practice without an account.
- **Nothing is borrowed.** Wick counts the full value of a position against the money in the account, not the small deposit that OANDA asks for.
- **Alpaca** [must approve an app](https://docs.alpaca.markets/us/docs/about-connect-api) before other people trade real money with it, and a product that is sold must say so in the application. Until then the address for real money is not in the program. The [application](https://docs.alpaca.markets/us/docs/registering-your-app) asks for a name, category, description, website, redirect address, terms of use and privacy policy. Nothing has been submitted. **Sign in with Alpaca**, for the paper account, is built and switched off until Alpaca has given Wick an id: see [connect](../connect/README.md).
- A part of a share gets a stop for one day at Alpaca. Wick sets it again while it runs. For whole shares it stays.

## Real money in three steps

1. **Connect.** Create a key at your platform. At an exchange for coins, allow reading and spot trading and leave withdrawals off. Type it into the app's own window. It goes into the key store of your computer (Credential Manager, Keychain or Secret Service), never into a file, a log or a chat. Wick tries it before it is kept, and shows your free money. The app can't see whether withdrawals are off, so check that yourself.
2. **One small real trade.** You hold a button. Wick buys one euro at OANDA (about $1), or the smallest amount of Bitcoin that can also be sold again (about $2 at Binance.US and $6 at Binance.com in December 2026), places a stop there, and sells again. Only when all three work does the platform open for step 3, on this computer.
3. **Limits.** The most for one trade, for all new trades of a day, in total, and the loss in a day that stops new trades. At most $500, $1,000 and $2,000. They hold for 30 days, then you look at them again.

After that, **Trade for me** or **Ask me first**, as in practice. The choice for real money is separate from the one for practice. Trade for me goes on by itself after a restart until you press Pause.

## Left out

Coinbase starts at up to [0.60%](https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees) for an order that fills at once by its own page, and 0.90% in the US since September 2026 by a guide of another company. Kraken starts at [0.80%](https://www.kraken.com/pro/fees). Both would cost Vault Drake more than its trades earned in the test. Another platform is one class in `platforms.py`.

The test results in [ACTIVITY.md](ACTIVITY.md) hold here too: in 2026 Vault Drake lost 27% a year, Keycap Cat 2% and Nightveil 2%. No currency rule that was tested earned its costs.

## How an order is handled

- It is written down first and marked as sent before it leaves. After a lost answer or a crash it is looked up by its own number and never sent again.
- A purchase costs at most 0.5% more than the price that was shown. What does not fill at once, or within 20 seconds at Alpaca, is dropped.
- Every open trade gets a stop that rests at the platform and works while the computer is off. It sells down to 3% below the stop price. After a larger jump it waits, and Wick sells when it runs again.
- Other exits (the strategy, the planned date) need Wick to run. Wick lifts the stop, then sells.
- Fees are taken in coins at a purchase, so a rest smaller than the exchange's step can stay in the account. It is sold with the next sale of that coin.
- Coins that the owner sold or moved elsewhere are noticed. Wick then waits instead of selling something that is not there.
- Trades under $10 are not made, because they could not always be sold again.
- A bot that holds real positions can't be changed for another one, so nothing is left unwatched.

## Not done

- A real account: UNVERIFIED for all three platforms, and so are orders in the practice accounts of OANDA and Alpaca. Binance.com can't be reached from where this was built.
- The USB messages protect against mistakes, not against another program on the same computer. Approvals are not signed.
- No lawyer has looked at selling this in any country.

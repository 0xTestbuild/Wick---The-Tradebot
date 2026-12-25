# Alpaca's sign-in

With it, a buyer presses **Sign in with Alpaca** instead of copying a key. It is **switched off**, like everything else from Alpaca since version 1.6.1: `CLIENT_ID` and `HELPER` in `companion/wick_companion/signin.py` are empty until Alpaca has given Wick its own id. It asks for the practice account only (`env=paper`).

Alpaca's [guide](https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api) wants the app's secret on a server that users can't see. `worker.mjs` is that server: one file for Cloudflare Workers. It adds the secret, passes the token on to the app, and stores nothing. While it is down, existing connections go on working, and new ones can use a key.

To switch it on:

1. Put `worker.mjs` online with three secrets: `CLIENT_ID` and `CLIENT_SECRET` from Alpaca, and `TICKET_KEY`, a long random text.
2. At Alpaca, enter `https://ADDRESS/alpaca/return` as the redirect address.
3. Fill in `CLIENT_ID` and `HELPER` in `signin.py`. The secret never goes into this repository.

Tested against a simulated Alpaca (`tests/test_signin.py`). With the real one: UNVERIFIED, because there is no id yet.

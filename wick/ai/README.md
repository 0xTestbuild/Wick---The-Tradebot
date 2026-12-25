# Notes for OG, Wick's own AI

OG is chosen, built and hosted in its own project. This folder holds what the Wick app expects from it, a small server that already speaks that language, and what was learned on 2026-12-24. The app has no address for OG yet (`ADDRESS` in `companion/wick_companion/opinion.py` is empty), so it says that OG opens soon.

## What the app sends and gets back

`POST <address>/opinion`, only over https. The one exception is `http://127.0.0.1:PORT`, for an OG on the same computer.

```
Authorization: Wick-Plus WICK-PLUS-AQBa...            one or more codes, separated by spaces
{"bot": "keycap", "symbol": "BTC/USD", "bar": "2026-12-24T08:00", "buys": true, "rule": "break55",
 "figures": {"change_1": 0.9, "change_5": 1.8, "change_21": 3.9, "change_63": 9.0, "change_250": 21.0,
             "from_50": 2.6, "from_200": 6.9, "from_high": 0.0, "from_low": 6.4, "average_move": 0.8}}
```

Figures are percent, rounded to one decimal, from finished bars only. The answer, status 200:

```
{"view": "agree" | "doubt" | "unclear", "reason": "at most 420 letters", "watch": "at most 260 letters", "model": "a name"}
```

Other answers: 401 code not valid, 402 Wick Plus has ended, 429 enough for today, 503 busy, anything else means not available. The app waits 90 seconds for an answer. If none comes, or one from 500 up, the app says that OG is waking up and asks again after one, three and ten minutes. After that it asks again about an idea at most every ten minutes. It never holds a trade for an answer, and an answer changes no trade.

- **Never sent:** keys, account names, balances, amounts, orders, limits, forecasts, or anything the owner typed.
- **Fixed shape:** `opinion.checked` refuses every other question, so a customer can't use the AI for something else or talk it into anything. The words for the model are made on the server by `opinion.words` from Wick's own texts.
- **Checked answers:** `opinion.answer` runs on the server and again in the app. An answer with a number that was not in the question, in digits or in words, a link, or a promise is thrown away. It compares the number only, not what it counts, and it can't notice a wrong conclusion in words.

## Sign-in

A Wick Plus code is the account. It is signed with the seller's Ed25519 key and holds a version, the days (31, 90 or 366) and a number, nothing about the buyer. `plus.read` checks it with the public key in `plus.py`, so the server needs no secret and no list of customers. The server counts the days from the first time it sees a number, adds up several codes with `plus.end`, allows 150 questions a day for one code, and can switch a number off after a refund. The private key is not in this repository.

## Tried and estimated

| | |
| --- | --- |
| Tested | `server.py` with the app, from idea to page: `tests/test_plus.py`, with a stand-in for the model |
| Tested | 300 customers asking the same new question at once: all 300 answered, the model worked once. Finished answers: about 60 a second on a small machine with 4 processor cores |
| Tested | Qwen3.5 9B in Ollama, without a graphics chip: about 40 seconds for one answer in usable form. In the first five situations of `try_model.py` four views were as expected. It doubted a normal breakout, because it misread the size of the last bar. The question now says whether a bar was normal, large or huge, and only the first situation was run again after that |
| Tested once | Qwen3.5 4B: two situations, usable form, 17 seconds, one of two as expected, with older instructions |
| Failed here | Gemma 4 12B needs more than the memory that was free. Its licence was not looked up on its model card |
| Read | Licences on Hugging Face: Qwen3.5 4B and 9B, Qwen3.8 27B and gpt-oss-20b are under Apache 2.0, which allows commercial use. Downloads from Ollama: 3.3, 6.6 and 14 GB for Qwen3.5 4B, 9B and gpt-oss-20b |
| Estimated | At most a few hundred different questions a day for all six bots together, because every owner of a bot asks about the same finished bars. So the number of customers matters little, only the first one waits |
| Not known | The chip and memory of the Mac, and the speed there. Whether opinions are any good for trading: nobody has tested that, and nothing may claim it |

No model was trained or tuned. "Tuned" here means the instructions, the note on each rule, the fixed answer form and the checks in `server.py`.

## Open questions for hosting

- A Mac sleeps with its lid closed. Then the app says that OG can't be reached, and the bot trades by its rules as always.
- Cloudflare Tunnel was looked at as the way in: only outgoing connections, a fixed address needs a domain managed at Cloudflare, and quick tunnels without an account are for tests only, by Cloudflare's own words. A request may take at most about 100 seconds (from its forum, not checked in its documentation). Nothing was installed or opened.

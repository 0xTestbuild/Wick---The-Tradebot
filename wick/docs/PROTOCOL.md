# USB messages, version 1

USB serial. One message per line: JSON, a tab, the CRC32 of the JSON as 8 hex digits, a newline. At most 1024 bytes. Damaged lines are dropped. The code is `wick_proto.py`, the same file on both ends.

The computer sends nothing until the port has said a valid `hello`.

| Robot to computer | Fields | Meaning |
| --- | --- | --- |
| `hello` | v, fw, model, uid | sent each second until answered |
| `turn` | n | dial clicks |
| `press` | | short press |
| `approve` | id, digest | a full hold on this preview. Repeated until answered |
| `pause` | | repeated until the status says paused |
| `resume` | | Pause was held for one second |
| `alive` | bad, dial | each second. `dial` false means the dial cable is loose |

| Computer to robot | Fields | Meaning |
| --- | --- | --- |
| `welcome` | v | the version. Another version ends the conversation |
| `status` | mode, state, tone, light, paused, streaming, level, quiet, model | twice a second. `mode` is on every linked screen |
| `card` | title, big, lines, foot, and tones. The home card (`kind` idle) has label, amount and tone | a screen for reading |
| `preview` | id, mode, side, symbol, qty, type, price, fee, total, ttl, opens | one exact order |

## A purchase

```
computer  {"t":"preview","id":"5f0c...","mode":"PAPER","side":"BUY","symbol":"ACME","qty":"1","type":"MARKET","price":"9.90","fee":"$0.10","total":"$10.00","ttl":20,"opens":true}
robot     {"t":"approve","id":"5f0c...","digest":"1d2c3b4a"}
computer  {"t":"card","kind":"order","title":"BUY ACME","big":"PENDING",...}
computer  {"t":"card","kind":"order","title":"BUY ACME","big":"FILLED","lines":["1 at 9.90","FEE $0.10"],...}
```

The `digest` is the CRC32 of `id|mode|side|symbol|qty|type|price|fee|total`. The robot calculates it from what its screen shows. CRC32 catches mistakes, not an attacker: any program that can open the port can send these messages. Live use needs more, see [LIVE_USE.md](LIVE_USE.md).

## Rules

- An approval needs a preview that was visible for 0.4 seconds, a press that began after that, and a hold of 1.2 seconds.
- The computer accepts it only for the current preview, once, within 20 seconds, with an equal digest and an unchanged price, not in streaming mode, not while an order is uncertain and, for an entry, not while paused.
- The preview's ID gives the order its permanent ID, `wick-<id>`. The computer stores it before sending. The same approval again shows the same order and sends nothing.
- No reply from the broker makes the order UNKNOWN. The computer asks the broker for that ID and does not resend. Nothing else is approved until this is settled.
- Three seconds of silence, or an unplugged cable, pause new entries on the computer. Protective exits go on. After reconnecting, orders are reconciled first and entries stay paused until the owner resumes.
- Order words: PENDING, PARTIAL FILL, FILLED, REJECTED, NO REPLY YET, NOT FILLED. Old prices show STALE DATA.

A trading program connects through the `Desk` interface in `wick_companion/desk.py`. The simulator and the Horizon Lab adapter both provide it.

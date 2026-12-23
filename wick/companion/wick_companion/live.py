"""Live account: real money in the owner's own account at an exchange, and a rehearsal on a simulated broker.

Real money starts with the owner's own hand: a key of the owner's account, one small trade that is bought, protected and sold again, and
the owner's limits. Nothing here can happen from the practice account, and no key is ever asked for outside the app's own window.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .bots import Bot, kind
from .desk import CENT, D, EXPIRED, FILLED, REJECTED, LiveRefused, Offer, Refused, usd
from .exchange import EXCHANGES, SLIP, Binance, LiveBroker, Venue, down
from .practice import PracticeDesk
from .simulator import SimBroker

HOURS = 24                      # a rehearsal
DAYS = 30                       # real money. Then the owner looks at the limits again
MAX_ORDER, MAX_DAY, MAX_TOTAL = D(500), D(1000), D(2000)          # nobody can set more than this, whatever they type


@dataclass(frozen=True)
class Limits:
    order: Decimal                  # one new trade
    day: Decimal                    # all new trades of one day
    total: Decimal                  # everything held at once
    loss: Decimal                   # realized loss of one day that ends new trades

    @classmethod
    def read(cls, m: dict[str, Any]) -> "Limits":
        try:
            x = cls(*(D(str(m[k])).quantize(CENT) for k in ("order", "day", "total", "loss")))
        except (KeyError, InvalidOperation, ValueError):
            raise ValueError("Fill in all four limits as amounts in dollars") from None
        if not all(v.is_finite() and v > 0 for v in (x.order, x.day, x.total, x.loss)):
            raise ValueError("Every limit must be more than $0")
        if x.order > MAX_ORDER or x.day > MAX_DAY or x.total > MAX_TOTAL:
            raise ValueError(f"The highest possible limits are {usd(MAX_ORDER)} per trade, {usd(MAX_DAY)} per day and {usd(MAX_TOTAL)} in total")
        if not x.order <= x.day <= x.total or x.loss > x.total:
            raise ValueError("One trade can't be above the day's limit, the day's limit can't be above the total, and the loss can't be above the total")
        return x


@dataclass(frozen=True)
class Activation:
    limits: Limits
    until: datetime

    @classmethod
    def make(cls, limits: Limits, yes: bool, now: datetime, hours: int = HOURS) -> "Activation":
        if yes is not True:
            raise ValueError("Hold the button to switch it on")
        return cls(limits, now + timedelta(hours=hours))


def allow(broker: Any) -> None:
    """The lock. The simulated broker passes. A real exchange passes only after the owner made a first small trade with it on this computer."""
    if type(broker) is SimBroker or (isinstance(broker, LiveBroker) and broker.unlocked):
        return
    raise LiveRefused("Make the first small trade with this exchange first")


class Limited(PracticeDesk):
    """An account with the owner's limits on top of the risk level."""

    def __init__(self, home, bot, feeds, activation: Activation, **kw: Any):
        super().__init__(home, bot, feeds, budget=activation.limits.total, **kw)
        allow(self.broker)
        self.activation = activation

    def spent_today(self) -> Decimal:
        day = self.today()
        rows = self.db.execute("SELECT i.qty, i.price, i.filled, i.state FROM intents i JOIN reasons r ON r.intent=i.intent WHERE i.opens=1 AND substr(r.at,1,10)=?", (day,))
        return sum((D(q if s in ("PENDING", "PARTIAL", "UNKNOWN", "FILLED") else f) * D(p) for q, p, f, s in rows), D(0))

    def lost_today(self) -> Decimal:
        return -sum((min(D(x["net"]), D(0)) for x in self.finished() if x["at"][:10] == self.today()), D(0))

    def limit(self, value: Decimal) -> str:
        lim, held = self.activation.limits, sum((self.lot(s).cost for s in self.held()), D(0))
        if self.feeds.now() >= self.activation.until:
            return "Activation has expired"
        if self.lost_today() >= lim.loss:
            return "Daily loss limit reached"
        if value > lim.order:
            return "Above your limit per trade"
        if self.spent_today() + value > lim.day:
            return "Above your limit per day"
        return "Above your total limit" if held + value > lim.total else ""

    def amount(self, symbol: str, stop: float | None = None) -> Decimal:
        """Never offer more than one trade may cost."""
        q, p = super().amount(symbol, stop), self.side_price(symbol, "BUY")
        if not q:
            return q
        step = self.step(symbol)
        q = min(q, (self.activation.limits.order * D("0.99") / p) // step * step)
        return q if q * p >= self.least(symbol) else D(0)

    def check(self, o: Offer) -> None:
        super().check(o)
        if o.opens and (w := self.limit(o.total)):
            raise Refused(w)

    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        allow(self.broker)
        super().submit(intent, o, protective=protective)


class Rehearsal(Limited):
    """The live path with every limit, on the simulated broker."""
    name = "Live rehearsal"
    note = "Simulated broker. No real order can leave."


def fits(bot: Bot) -> Bot | None:
    """The bot with the markets that an exchange for coins offers, or None."""
    coins = tuple(s for s in bot.symbols if kind(s) == "crypto")
    return replace(bot, symbols=coins) if coins else None


def proven(home: Path | str, key: str) -> bool:
    """Did the owner's first trade with this exchange go all the way through on this computer? home is a folder inside the exchange's records."""
    return str(home) != ":memory:" and (Path(home).parent / "first-trade.json").exists() and json.loads((Path(home).parent / "first-trade.json").read_text()).get("exchange") == key


class FirstTrade:
    """The owner's first real trade with an exchange: the smallest purchase, a stop that rests there, and the sale. It checks the whole path with little money."""
    COIN = "BTC/USD"

    def __init__(self, home: Path, exchange: Binance, *, wait: Callable[[float], None] = time.sleep, start: bool = True):
        self.home, self.exchange, self.wait, self.lines, self.over, self.good = home, exchange, wait, [], False, False
        self.start = start

    def say(self, text: str) -> None:
        self.lines.append(text)

    def run(self) -> None:
        b = None
        try:
            folder = self.home / f"first-{int(time.time())}"
            b = LiveBroker(folder / "exchange.sqlite", self.exchange, (self.COIN,), allow, True, start=self.start)
            self._go(b)
        except Exception as e:
            self.say(f"Stopped: {e}")
            held = self.got(b)[0] if b else D(0)
            if held > 0:
                self.say(f"Up to {held:f} BTC from this trade may still be in your account, and an order may be open. Look at your open orders at {self.exchange.name}.")
        finally:
            if b:
                b.close()
            self.over = True

    @staticmethod
    def got(b: LiveBroker) -> tuple[Decimal, Decimal, Decimal]:
        """Coins still held, dollars gained or lost, fees."""
        coins = usd = fees = D(0)
        for r in b.reports(0):
            q, p, f = D(r["qty"]), D(r["price"]), D(r["fee"])
            sale = not r["client_id"].startswith("wickfirst-buy")
            coins, usd, fees = coins + (-q if sale else q), usd + (q * p if sale else -q * p) - f, fees + f
        return coins, usd, fees

    def _until(self, b: LiveBroker, done: Callable[[], Any], what: str) -> Any:
        for _ in range(90):
            if not self.start:
                b.step()
            if x := done():
                return x
            if b.problem.startswith(f"{self.exchange.name} did not accept"):
                raise RuntimeError(b.problem)
            self.wait(1)
        raise RuntimeError(f"{what} took too long. {b.problem}")

    def _end(self, b: LiveBroker, i: str, what: str) -> Any:
        o = self._until(b, lambda: (lambda o: o if o["step"] == b.DONE else None)(b.lookup(i)), what)
        if o["state"] != FILLED:
            raise RuntimeError(f"{what} was not filled. {b.reports(0)[-1]['reason'] if b.reports(0) else ''}")
        return o

    def _go(self, b: LiveBroker) -> None:
        c, x = self.COIN, self.exchange
        self._until(b, lambda: b.money and c in b.rules and c in b.quotes and c in b.rates, "Connecting")
        if not b.money.trades:
            raise RuntimeError(f"{x.name} does not let this key trade. Allow spot trading for it")
        r, ask, n = b.rules[c], b.quotes[c].ask, int(time.time())
        qty = (down(r.least * D("1.2") / ask, r.step) / r.step + 2) * r.step        # one step is lost to the fee, and the sale still needs the smallest value
        self.say(f"Connected. Your fee is {100 * b.rates[c]:.3f}% per order. The smallest trade that can also be sold again is {usd(qty * ask)}.")
        if b.money.free.get(x.QUOTE, D(0)) < qty * ask * D("1.01"):
            raise RuntimeError(f"There are only {b.money.free.get(x.QUOTE, D(0)):.2f} {x.QUOTE} free in your account. Nothing was bought")
        b.submit(f"wickfirst-buy-{n}", "BUY", c, qty, ask)
        self._end(b, f"wickfirst-buy-{n}", "The purchase")
        held = self.got(b)[0]
        self.say(f"Bought {held:f} BTC.")
        b.submit(f"wickfirst-stop-{n}", "SELL", c, held, ask * D("0.95"), "STOP")
        self._until(b, lambda: b.lookup(f"wickfirst-stop-{n}")["step"] in (b.OPEN, b.DONE), "The stop")
        guarded = b.lookup(f"wickfirst-stop-{n}")["step"] == b.OPEN
        self.say("A stop 5% lower rests at the exchange." if guarded else "The exchange refused the stop. Real money stays locked until this works.")
        b.submit(f"wickfirst-sell-{n}", "SELL", c, held, b.quotes[c].bid)
        self._end(b, f"wickfirst-sell-{n}", "The sale")
        _, net, fees = self.got(b)
        left = b.dust(c)
        self.say(f"Sold again. Result {usd(net, True)}, fees {usd(fees)}." + (f" {left:f} BTC, worth about {usd(left * ask)}, is too small to sell and stays in your account." if left else ""))
        if guarded:
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / "first-trade.json").write_text(json.dumps({"exchange": x.key, "at": datetime.now().astimezone().isoformat(timespec="seconds"), "result": str(net), "fees": str(fees)}))
            self.good = True


class Live(Limited):
    """Real money at the owner's exchange. Same rules, risk levels and exits as practice, with the owner's limits on top.

    Every open trade has a stop that rests at the exchange, so it also works while this computer is off.
    """
    mode = "LIVE"
    note = "Real money in your own account."

    def __init__(self, home: Path, bot: Bot, feeds: Any, exchange: Binance, activation: Activation, *, start: bool = True, **kw: Any):
        b = LiveBroker(home / "exchange.sqlite" if str(home) != ":memory:" else home, exchange, bot.symbols, allow, proven(home, exchange.key), start=start, **({"clock": kw["clock"]} if "clock" in kw else {}))
        super().__init__(home, bot, Venue(feeds, b), activation, broker=b, **kw)
        self.name = exchange.name
        self.sold_at, self.stop_at = -1e9, {}
        self._activate(activation)

    # --- what is remembered between starts ---
    @staticmethod
    def remembered(home: Path) -> Activation | None:
        """The activation in the records of an earlier start, also when it has expired."""
        f = home / "activation.json"
        try:
            m = json.loads(f.read_text())
            return Activation(Limits.read(m), datetime.fromisoformat(m["until"]))
        except (OSError, ValueError, KeyError):
            return None

    @staticmethod
    def remember(home: Path, a: Activation) -> None:
        home.mkdir(parents=True, exist_ok=True)
        t = home / "activation.new"
        t.write_text(json.dumps({**{k: str(v) for k, v in asdict(a.limits).items()}, "until": a.until.isoformat()}))
        t.replace(home / "activation.json")

    def _activate(self, a: Activation) -> None:
        """Another total is money added to or taken from the bot's part of the account. It is neither a gain nor a loss."""
        self.activation = a
        more = a.limits.total - self.budget
        if more:
            self.db.execute("INSERT INTO entries(ref,symbol,kind,amount,qty,price) VALUES(?,'','funding',?,'0','0')", (f"fund-{self.db.execute('SELECT COUNT(*) FROM entries').fetchone()[0]}", str(more)))
            for k in ("peak", "day_value"):
                if self.get(k):
                    self.put(k, str(D(self.get(k)) + more))

    @property
    def budget(self) -> Decimal:
        return sum((D(r[0]) for r in self.db.execute("SELECT amount FROM entries WHERE kind='funding'")), D(0))

    # --- the exchange's own numbers ---
    def rate(self, symbol: str) -> Decimal:
        return self.broker.rates.get(symbol, D("0.01"))             # unknown counts as expensive

    def step(self, symbol: str) -> Decimal:
        r = self.broker.rules.get(symbol)
        return r.step if r else D(1)

    def least(self, symbol: str) -> Decimal:
        r = self.broker.rules.get(symbol)
        return max(D(10), 3 * r.least) if r else D("Infinity")      # leaves room for a sale after a fall

    def assumed(self, symbol: str) -> str:
        r = self.broker.rates.get(symbol)
        return f"Your fee at {self.name}: {100 * r:.3f}% per order" if r is not None else "Waiting for your fee"

    def missing(self, symbol: str) -> bool:
        """The owner's account holds fewer coins than Wick bought. Somebody sold or moved them."""
        m, lot = self.broker.money, self.lot(symbol)
        return bool(m and lot and self.broker.money_at > self.sold_at + 1 and not self.busy(symbol) and m.total.get(symbol[:-4], D(0)) < lot.qty * D("0.995"))

    def block(self, symbol: str, own: bool = False) -> str:
        if w := super().block(symbol, own):
            return w
        if symbol not in self.broker.rules or symbol not in self.broker.rates or self.broker.money is None:
            return self.broker.problem or f"Waiting for {self.name}"
        if not self.broker.money.trades:
            return f"{self.name} does not let this account trade"
        if self.failed(symbol, "BUY", 300):
            return "The last order was not filled. Next try in a few minutes"
        return ""

    def busy(self, symbol: str) -> bool:
        """A stop at the exchange, also one that has sold a part, never holds up a sale. The sale lifts it first."""
        return self.db.execute("SELECT 1 FROM intents WHERE symbol=? AND state IN ('PENDING','PARTIAL','UNKNOWN') AND intent NOT LIKE 'wickstop-%'", (symbol,)).fetchone() is not None

    def failed(self, symbol: str, side: str, minutes_s: float) -> bool:
        r = self.db.execute("SELECT i.state, r.at FROM intents i JOIN reasons r ON r.intent=i.intent WHERE i.symbol=? AND i.side=? AND i.intent NOT LIKE 'wickstop-%' ORDER BY i.rowid DESC LIMIT 1", (symbol, side)).fetchone()
        return bool(r and r["state"] in (REJECTED, EXPIRED) and (self.feeds.now() - datetime.fromisoformat(r["at"])).total_seconds() < minutes_s)

    def resting(self, s: str) -> bool:
        return self.missing(s) or self.failed(s, "SELL", 30)

    def check(self, o: Offer) -> None:
        super().check(o)
        if o.opens and o.total * (1 + SLIP) > self.broker.money.free.get(self.broker.exchange.QUOTE, D(0)):
            raise Refused(f"Not enough free dollars at {self.name}")

    # --- stops at the exchange ---
    def _stops(self) -> None:
        for s in self.held():
            if self.busy(s) or self.missing(s) or self.broker.stop_of(s) or self.clock() < self.stop_at.get(s, -1e9) + 5 or s not in self.broker.rules or self.exit_reason(s)[0]:
                continue
            n, lot = self.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0], self.lot(s)
            i, at = f"wickstop-{n}-{self.feeds.now():%m%d%H%M%S}", self.stop_price(s)
            if at <= 0:
                continue
            self.stop_at[s] = self.clock()
            self.note_reason(i, {"why": "Protective stop"})
            self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,0,'RESTING','0','',1)", (i, "SELL", s, self.bot.horizon, str(lot.qty), str(at)))
            self.broker.submit(i, "SELL", s, lot.qty, at, "STOP")
        for r in self.db.execute("SELECT intent FROM intents WHERE state='RESTING'").fetchall():
            o = self.broker.lookup(r[0])
            if o is None or (o["step"] == "DONE" and o["state"] in (REJECTED, EXPIRED) and D(o["given"]) == 0):
                self._state(r[0], EXPIRED, "The exchange refused this stop. This computer watches it" if o is not None and o["state"] == REJECTED else "Lifted")

    def guarded(self, s: str) -> bool:
        o = self.broker.stop_of(s)
        return bool(o and o["step"] == "OPEN")

    def _exits(self) -> None:
        super()._exits()
        self._stops()

    def _closed(self, symbol: str, horizon: str, protective: bool) -> None:
        super()._closed(symbol, horizon, protective)
        self.sold_at = self.clock()

    def settle(self, symbol: str) -> None:
        """The owner sold or moved these coins elsewhere. Wick takes them off its records at the price it paid, because it does not know the result."""
        if not self.missing(symbol):
            raise Refused("These coins are still in your account")
        lot = self.lot(symbol)
        self.broker.lift(symbol)
        i = f"outside-{self.db.execute('SELECT COUNT(*) FROM intents').fetchone()[0]}"
        self.note_reason(i, {"why": "Sold or moved outside Wick, result unknown"})
        self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,0,'FILLED',?,'Sold or moved outside Wick',1)", (i, "SELL", symbol, lot.horizon, str(lot.qty), str(lot.cost / lot.qty), str(lot.qty)))
        self.db.execute("INSERT INTO entries(ref,intent,symbol,kind,amount,qty,price) VALUES(?,?,?,'sell',?,?,?)", (i, i, symbol, str(lot.cost), str(lot.qty), str(lot.cost / lot.qty)))

    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        self.sold_at = self.clock()                                 # balances read before this order do not count
        super().submit(intent, o, protective=protective)

    def close(self) -> None:
        self.broker.close()                                         # first the second thread, then the records
        self.db.close()
